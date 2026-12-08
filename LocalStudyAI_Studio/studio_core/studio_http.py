"""Native single-port HTTP routes replacing the embedded Streamlit auxiliary UI."""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import re

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import common, credentials, experts, jobs, planning, providers, web_search
from .http_utils import attachment_headers, read_json_dict, run_json
from .planning_pdf import export_pdf


def _projects_dir() -> Path:
    return common.ROOT / 'planning' / 'projects'


def _save_uploaded_stream(filename: str, data: bytes) -> str:
    from studio_indexer import CODE_EXTS, MAX_TEXT_FILE_BYTES, SECRET_NAMES, TEXT_EXTS, VIDEO_EXTS
    clean = common.safe_upload_name(filename)
    if clean.lower() in SECRET_NAMES:
        raise ValueError(f'비밀정보가 포함될 수 있는 파일명입니다: {clean}')
    ext = Path(clean).suffix.lower()
    if ext in (TEXT_EXTS | CODE_EXTS) and len(data) > MAX_TEXT_FILE_BYTES:
        raise ValueError(f'20MB보다 큰 텍스트/코드 파일은 등록할 수 없습니다: {clean}')
    if ext == '.pdf':
        folder = common.PDF_DIR
    elif ext in VIDEO_EXTS:
        folder = common.VIDEO_DIR
    elif ext in TEXT_EXTS:
        folder = common.DOCUMENT_DIR
    elif ext in CODE_EXTS:
        folder = common.CODE_DIR
    else:
        raise ValueError(f'지원되지 않는 확장자입니다: {clean}')
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / clean
    stem = target.stem
    n = 2
    while target.exists():
        target = folder / f'{stem}_{n}{ext}'
        n += 1
    target.write_bytes(data)
    return target.relative_to(common.ROOT).as_posix()


async def library_upload(request):
    try:
        form = await request.form()
        files = form.getlist('files') or form.getlist('file')
        if not files:
            raise ValueError('업로드할 파일을 선택해 주세요.')
        saved = []
        for item in files:
            name = getattr(item, 'filename', '') or 'upload.txt'
            data = await item.read()
            if not data:
                raise ValueError(f'빈 파일은 등록할 수 없습니다: {name}')
            rel = await run_in_threadpool(_save_uploaded_stream, name, data)
            saved.append(rel)
        return JSONResponse({'saved': saved, 'count': len(saved)})
    except ValueError as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)
    except Exception:
        return JSONResponse({'error': '파일 저장 중 오류가 발생했습니다.'}, status_code=500)


def _indexing_snapshot():
    from studio_indexer import CATEGORIES, CATEGORY_LABELS, category_of, scan_files
    info = jobs.status()
    manifest = common.read_json(common.STUDIO_DIR / 'manifest.json', {'files': {}, 'failed': {}})
    entries = manifest.get('files', {})
    failures = manifest.get('failed', {})
    pdfs, videos, documents = scan_files()
    sources = pdfs + videos + documents
    counts = Counter(category_of(p) for p in sources)
    completed, waiting = Counter(), Counter()
    for path in sources:
        rel = path.relative_to(common.ROOT).as_posix()
        cat = category_of(path)
        existing = entries.get(rel, {})
        try:
            stat = path.stat()
            same = (existing.get('size'), existing.get('mtime_ns')) == (stat.st_size, stat.st_mtime_ns)
        except OSError:
            same = False
        if existing and same and rel not in failures:
            completed[cat] += 1
        else:
            waiting[cat] += 1
    modes = Counter(x.get('mode', '?') for x in entries.values())
    progress = common.read_json(common.STUDIO_DIR / 'progress.json', {})
    log_text = jobs.log_tail(info, limit=32768, max_lines=150) if info.get('log') else ''
    return {
        'job': info,
        'progress': progress,
        'log': log_text,
        'categories': [
            {
                'id': cat,
                'label': CATEGORY_LABELS[cat],
                'found': counts[cat],
                'completed': completed[cat],
                'waiting': waiting[cat],
            }
            for cat in CATEGORIES
        ],
        'failures': failures,
        'summary': {
            'legacy': modes.get('legacy', 0),
            'studio': modes.get('studio', 0),
            'failed': len(failures),
        },
        'studio_dir': str(common.STUDIO_DIR),
    }


async def indexing_status(request):
    return await run_json(_indexing_snapshot, fallback_error='임베딩 상태를 조회하지 못했습니다.')


async def indexing_start(request):
    try:
        data = await read_json_dict(request)
    except (ValueError, TypeError):
        data = {}
    category = data.get('category', 'all')
    return await run_json(
        jobs.start_job,
        'studio',
        category,
        caught=(ValueError, RuntimeError, FileNotFoundError),
    )


async def indexing_cancel(request):
    return await run_json(jobs.cancel_job, caught=(RuntimeError,))


def _load_plan(doc_id: str) -> dict:
    if not re.fullmatch(r'[a-f0-9]{32}', doc_id):
        raise ValueError('기획서 식별자가 올바르지 않습니다.')
    projects = _projects_dir()
    revisions = sorted((projects / doc_id).glob('*.json'), reverse=True)
    if not revisions:
        raise ValueError('저장된 기획서를 찾지 못했습니다.')
    return planning.load_document(projects, revisions[0])


def _list_plans() -> dict:
    projects = _projects_dir()
    docs = []
    for path in planning.saved_documents(projects):
        try:
            doc = planning.load_document(projects, path)
            docs.append({
                'id': doc['id'],
                'title': doc['title'],
                'version': doc['version'],
                'updated': doc.get('updated', ''),
            })
        except (OSError, ValueError):
            continue
    return {'documents': docs, 'default_titles': planning.DEFAULT_TITLES}


async def planning_list(request):
    return await run_json(_list_plans)


async def planning_create(request):
    try:
        data = await read_json_dict(request, error='올바른 요청 형식이 아닙니다.')
    except (ValueError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)

    def _create():
        if data.get('import_json'):
            doc = planning.import_document(str(data['import_json']).encode('utf-8'))
        else:
            doc = planning.new_document()
            for field in ('title', 'version', 'author', 'genre', 'platform', 'idea', 'confirmed'):
                if isinstance(data.get(field), str) and data[field].strip():
                    doc[field] = data[field].strip()
            planning.validate_document(doc)
        planning.save_document(_projects_dir(), doc)
        return doc

    return await run_json(_create, caught=(ValueError, TypeError))


async def planning_detail(request):
    return await run_json(_load_plan, request.path_params['doc_id'], error_status=404, caught=(ValueError,))


async def planning_save(request):
    try:
        data = await read_json_dict(request)
        doc_id = request.path_params['doc_id']
        if data.get('id') != doc_id:
            raise ValueError('기획서 식별자가 일치하지 않습니다.')
    except (ValueError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)

    def _save():
        _load_plan(doc_id)
        doc = planning.validate_document({**data, 'updated': planning.now()})
        planning.save_document(_projects_dir(), doc)
        return doc

    return await run_json(_save, caught=(ValueError, TypeError))


async def planning_outline(request):
    try:
        data = await read_json_dict(request)
        outline = data.get('outline', '')
        if not isinstance(outline, str):
            raise ValueError('목차 텍스트가 올바르지 않습니다.')
    except (ValueError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)
    doc_id = request.path_params['doc_id']

    def _apply():
        doc = _load_plan(doc_id)
        planning.apply_outline(doc, outline)
        planning.save_document(_projects_dir(), doc)
        return doc

    return await run_json(_apply, caught=(ValueError, TypeError))


async def planning_generate(request):
    try:
        data = await read_json_dict(request, error='요청 형식이 올바르지 않습니다.')
        doc_id = request.path_params['doc_id']
        task = data.get('mode', 'section')
        section_id = data.get('section_id', '')
        provider = data.get('provider', 'ollama')
        model = data.get('model', '')
        prov_label = common.provider_label(provider)
        if not isinstance(model, str) or not model.strip():
            raise ValueError('작성에 사용할 답변 모델을 먼저 선택하세요.')
    except (ValueError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)

    def _run():
        from . import web_api
        if model not in web_api.models(provider)['models']:
            raise ValueError('실제 조회된 답변 모델을 선택해 주세요.')
        doc = _load_plan(doc_id)
        target = None
        if task == 'section':
            target = next((s for s in doc['sections'] if s['id'] == section_id), None)
            if target is None:
                raise ValueError('작성할 절을 찾을 수 없습니다.')
        system, prompt = planning.planning_prompt(doc, task, target)
        key = credentials.get_gemini_api_key() if provider == 'gemini' else ''
        text = ''.join(providers.stream_answer(prov_label, model, system, prompt, [], gemini_key=key))
        if task == 'section':
            planning.replace_body(doc, target, text, model)
        elif task == 'outline':
            planning.apply_outline(doc, text)
        elif task == 'review':
            doc['review'] = text.strip()
            doc['updated'] = planning.now()
        else:
            raise ValueError('지원하지 않는 생성 작업입니다.')
        planning.save_document(_projects_dir(), doc)
        return doc

    return await run_json(_run, caught=(ValueError, RuntimeError, TypeError))


async def planning_export(request):
    try:
        doc = await run_in_threadpool(_load_plan, request.path_params['doc_id'])
        fmt = request.query_params.get('format', 'pdf')
        title = doc['title'] or 'gdd'
        if fmt == 'markdown':
            return Response(
                planning.document_markdown(doc).encode('utf-8'),
                media_type='text/markdown; charset=utf-8',
                headers=attachment_headers(title, 'md'),
            )
        if fmt == 'json':
            return Response(
                planning.encode_document(doc),
                media_type='application/json; charset=utf-8',
                headers=attachment_headers(title, 'json'),
            )
        return Response(
            await run_in_threadpool(export_pdf, doc),
            media_type='application/pdf',
            headers=attachment_headers(title, 'pdf'),
        )
    except (ValueError, RuntimeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)


def _settings_snapshot() -> dict:
    from .common import KINDS
    env_key = os.environ.get('GEMINI_API_KEY', '').strip()
    stored_key = ''
    error = ''
    try:
        stored_key = credentials.get_gemini_api_key()
    except RuntimeError as exc:
        error = str(exc)
    source = 'env' if env_key else ('vault' if stored_key else 'none')
    return {
        'root': str(common.ROOT),
        'index_dir': str(common.INDEX_DIR),
        'studio_dir': str(common.STUDIO_DIR),
        'document_dir': str(common.DOCUMENT_DIR),
        'code_dir': str(common.CODE_DIR),
        'kinds': list(KINDS.values()),
        'gemini_configured': bool(stored_key),
        'gemini_source': source,
        'gemini_error': error,
        'auth_enabled': bool(os.environ.get('LOCALSTUDY_AUTH_TOKEN', '').strip()),
        'portable_mode': bool(os.environ.get('LOCALSTUDY_PORTABLE_DIR', '').strip()),
        'experts': [
            {'name': name, 'description': spec.description}
            for name, spec in experts.EXPERTS.items()
        ],
    }


async def settings_get(request):
    return JSONResponse(await run_in_threadpool(_settings_snapshot))


async def settings_gemini_key(request):
    try:
        data = await request.json()
        key = data.get('api_key', '') if isinstance(data, dict) else ''
        if not isinstance(key, str):
            raise ValueError('올바른 키 형식이 아닙니다.')
        cleaned = key.strip()
        from . import web_api
        if cleaned:
            await run_in_threadpool(credentials.save_gemini_api_key, cleaned)
            configured = True
        else:
            await run_in_threadpool(credentials.delete_gemini_api_key)
            configured = bool(os.environ.get('GEMINI_API_KEY', '').strip())
        web_api._models.pop('gemini', None)
        return JSONResponse({'configured': configured})
    except (ValueError, RuntimeError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)


async def settings_clear_cache(request):
    from . import web_api
    with web_search.LOCK:
        web_search._index = None
        web_search._token = None
    web_api._models.clear()
    return JSONResponse({'cleared': True})


def routes():
    return [
        Route('/api/library/upload', library_upload, methods=['POST']),
        Route('/api/indexing', indexing_status),
        Route('/api/indexing/start', indexing_start, methods=['POST']),
        Route('/api/indexing/cancel', indexing_cancel, methods=['POST']),
        Route('/api/planning', planning_list),
        Route('/api/planning', planning_create, methods=['POST']),
        Route('/api/planning/{doc_id}', planning_detail),
        Route('/api/planning/{doc_id}/save', planning_save, methods=['POST']),
        Route('/api/planning/{doc_id}/outline', planning_outline, methods=['POST']),
        Route('/api/planning/{doc_id}/generate', planning_generate, methods=['POST']),
        Route('/api/planning/{doc_id}/export', planning_export),
        Route('/api/settings', settings_get),
        Route('/api/settings/gemini-key', settings_gemini_key, methods=['POST']),
        Route('/api/settings/clear-cache', settings_clear_cache, methods=['POST']),
    ]
