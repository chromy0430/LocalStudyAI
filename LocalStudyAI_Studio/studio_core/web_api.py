"""Loopback-only HTTP adapter; original RAG/indexing implementations stay in place."""
import hashlib
import hmac
import json
import mimetypes
import os
import time
import threading
from pathlib import Path
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .common import VIDEO_EXTS, provider_label
from .experts import EXPERTS, resolve_expert
from .providers import installed_models, available_gemini_models, make_prompt, stream_answer
from .credentials import get_gemini_api_key
from . import web_search

_models = {}
_model_lock = threading.Lock()


def models(provider):
    with _model_lock:
        prior = _models.get(provider)
        if prior and time.monotonic()-prior[0]<45: return prior[1]
    key = get_gemini_api_key() if provider=='gemini' else ''
    error = ''
    try:
        names = available_gemini_models(key) if provider=='gemini' else installed_models()
        if provider=='gemini' and not key: error='설정에서 Gemini API 키를 저장해 주세요.'
    except RuntimeError as exc:
        names=[];error=str(exc)
    result={'models':names,'error':error,'provider':provider}
    with _model_lock: _models[provider]=(time.monotonic(),result)
    return result


def _validated_history(raw):
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 12:
        raise ValueError('대화 이력 형식이 올바르지 않습니다.')
    cleaned = []
    for item in raw:
        if not isinstance(item, dict) or item.get('role') not in ('user', 'assistant'):
            raise ValueError('대화 이력 항목이 올바르지 않습니다.')
        content = item.get('content', '')
        if not isinstance(content, str):
            raise ValueError('대화 이력 내용이 올바르지 않습니다.')
        text = content.strip()[:3000]
        if text:
            cleaned.append({'role': item['role'], 'content': text})
    # Keep newest turns within a 12,000-character total budget.
    kept = []
    total = 0
    for item in reversed(cleaned):
        if total + len(item['content']) > 12000:
            break
        kept.append(item)
        total += len(item['content'])
    kept.reverse()
    return kept


def validated(data):
    if not isinstance(data, dict):
        raise ValueError('올바른 질문 요청이 아닙니다.')
    question = data.get('question', '')
    if not isinstance(question, str) or not question.strip() or len(question) > 8000:
        raise ValueError('질문을 1~8,000자로 입력해 주세요.')
    data = {**data, 'question': question.strip()}
    if type(data.get('count', 6)) is not int or not 1 <= data.get('count', 6) <= 15:
        raise ValueError('검색 결과 개수는 1~15개여야 합니다.')
    data['count'] = data.get('count', 6)
    if any(type(data.get(name, False)) is not bool for name in ('generate', 'review')):
        raise ValueError('실행 설정이 올바르지 않습니다.')
    if data.get('search_mode', 'hybrid') not in ('hybrid', 'semantic', 'keyword'):
        raise ValueError('검색 방식이 올바르지 않습니다.')
    data['search_mode'] = data.get('search_mode', 'hybrid')
    data['expert'] = resolve_expert(data.get('expert'))
    if data.get('provider', 'ollama') not in ('ollama', 'gemini'):
        raise ValueError('제공자가 올바르지 않습니다.')
    if not isinstance(data.get('types', []), list) or any(t not in ('pdf', 'video', 'code', 'document') for t in data.get('types', [])):
        raise ValueError('자료 유형이 올바르지 않습니다.')
    if not isinstance(data.get('attachment', ''), str) or len(data.get('attachment', '')) > 16000:
        raise ValueError('첨부 텍스트는 16,000자 이하여야 합니다.')
    data['history'] = _validated_history(data.get('history'))
    return data


async def bootstrap(request):
    return JSONResponse({'experts':[{'value':key,'label':key,'description':value.description} for key,value in EXPERTS.items()],
                         'app':'LocalStudyAI Studio','interface':'Studio','read_only_index':True,
                         'single_port':True,'auth_enabled':bool(_auth_token())})


def _auth_token() -> str:
    return os.environ.get('LOCALSTUDY_AUTH_TOKEN', '').strip()


def _session_digest(token: str) -> str:
    return hmac.new(token.encode('utf-8'), b'localstudyai-studio-session-v1', hashlib.sha256).hexdigest()


def _is_authenticated(request) -> bool:
    token = _auth_token()
    if not token:
        return True
    auth_header = request.headers.get('authorization', '')
    if auth_header.startswith('Bearer ') and hmac.compare_digest(auth_header[7:].strip(), token):
        return True
    cookie = request.cookies.get('lsa_session', '')
    return bool(cookie and hmac.compare_digest(cookie, _session_digest(token)))


async def auth_status(request):
    return JSONResponse({'auth_enabled': bool(_auth_token()), 'authenticated': _is_authenticated(request)})


async def auth_login(request):
    token = _auth_token()
    if not token:
        return JSONResponse({'authenticated': True, 'auth_enabled': False})
    try:
        data = await request.json()
        supplied = str(data.get('token', '')) if isinstance(data, dict) else ''
    except (ValueError, TypeError):
        return JSONResponse({'error': '올바른 로그인 요청이 아닙니다.'}, status_code=400)
    if not supplied or not hmac.compare_digest(supplied, token):
        return JSONResponse({'error': '접속 비밀번호가 일치하지 않습니다.'}, status_code=401)
    response = JSONResponse({'authenticated': True})
    response.set_cookie(
        'lsa_session',
        _session_digest(token),
        httponly=True,
        samesite='lax',
        path='/',
        max_age=60 * 60 * 24 * 14,
    )
    return response


async def auth_logout(request):
    response = JSONResponse({'authenticated': False})
    response.delete_cookie('lsa_session', path='/')
    return response


async def model_list(request):
    provider=request.query_params.get('provider','ollama')
    if provider not in ('ollama','gemini'):return JSONResponse({'error':'지원하지 않는 제공자'},status_code=400)
    if request.query_params.get('refresh')=='1': _models.pop(provider,None)
    return JSONResponse(await run_in_threadpool(models,provider))


async def library(request):
    try:
        page=int(request.query_params.get('page',1))
        result=await run_in_threadpool(web_search.catalog,request.query_params.get('query','')[:300],page)
        return JSONResponse(result)
    except Exception:
        return JSONResponse({'error':'자료실을 읽지 못했습니다. 기존 인덱스의 경로와 상태를 확인하세요.'},status_code=500)


_FOLLOWUP_CUES = (
    '방금', '위에서', '앞에서', '이전', '해당', '이 방식', '그 방식',
    '이 코드', '그 코드', '이어서', '거기서', '여기서', '그거', '이거',
    'above', 'previous',
)


def _build_retrieval_query(question: str, history: list[dict]) -> str:
    """Anchor short or cue-referencing follow-up questions to prior user topic(s)."""
    if not history:
        return question
    user_msgs = [m['content'] for m in history if m.get('role') == 'user' and m.get('content')]
    if not user_msgs:
        return question
    folded = question.casefold()
    if len(question) < 90 or any(cue in folded for cue in _FOLLOWUP_CUES):
        last_user = user_msgs[-1]
        if len(user_msgs) > 1 and len(last_user) < 40:
            anchor = f'{user_msgs[0][:100]} {last_user[:80]}'
        else:
            anchor = last_user[:160]
        return f'{anchor} {question}'
    return question


def events(payload):
    def event(kind, **values):
        return json.dumps({'type': kind, **values}, ensure_ascii=False) + '\n'
    try:
        yield event('status', message='저장된 자료를 검색하고 있습니다…')
        history = payload.get('history') or []
        question = payload['question']
        retrieval_query = _build_retrieval_query(question, history)
        hits = web_search.retrieve({**payload, 'retrieval_query': retrieval_query})
        yield event('sources', sources=hits)
        if payload.get('generate'):
            provider = payload.get('provider', 'ollama')
            model = payload.get('model', '')
            if model not in models(provider)['models']:
                raise ValueError('실제 조회된 답변 모델을 선택해 주세요.')
            expert = resolve_expert(payload.get('expert'))
            system, user = make_prompt(question, hits, hits, expert, payload.get('attachment', ''))
            key = get_gemini_api_key() if provider == 'gemini' else ''
            from .media import reference_images
            images, labels = reference_images(hits, hits, maximum=2)
            user += '\n' + '\n'.join(labels)
            for text in stream_answer(provider_label(provider),
                                      model, system, user, images, gemini_key=key, history=history):
                yield event('delta', text=text)
        else:
            yield event('delta', text=f'관련 자료 {len(hits)}개를 찾았습니다. 오른쪽 출처 패널에서 원문을 확인해 주세요.' if hits else '검색 조건에 맞는 자료를 찾지 못했습니다. 검색어 또는 자료 종류를 바꿔 보세요.')
        yield event('done')
    except (ValueError, RuntimeError) as exc:
        yield event('error', message=str(exc))
        yield event('done')
    except Exception:
        yield event('error', message='검색 또는 응답 처리에 실패했습니다. 로컬 모델 캐시와 서버 로그를 확인하세요. 기존 자료는 변경하지 않았습니다.')
        yield event('done')


async def chat(request):
    try:
        if int(request.headers.get('content-length','0'))>100000:raise ValueError('요청이 너무 큽니다.')
        payload=validated(await request.json())
    except (ValueError,TypeError):
        return JSONResponse({'error':'질문, 첨부 길이 또는 검색 설정이 올바르지 않습니다.'},status_code=400)
    return StreamingResponse(events(payload),media_type='application/x-ndjson',headers={'Cache-Control':'no-store'})


async def source_preview(request):
    from .media import find_preview
    try:
        rel = request.query_params.get('file', '')
        page_str = request.query_params.get('page', '')
        corpus_obj = web_search.corpus()
        rows = corpus_obj.records
        preview_lookup = getattr(corpus_obj, 'preview_lookup', None)
        if preview_lookup is not None:
            row = preview_lookup.get((rel, page_str))
            if row is None:
                raise StopIteration()
        else:
            row = next(r for r in rows if r.get('file') == rel and str(r.get('page', '')) == page_str)
        preview = find_preview(row, rows)
        if not preview:
            raise ValueError()
        path = Path(preview).resolve()
        from .common import ROOT
        if not path.is_relative_to(ROOT):
            raise ValueError()
        return FileResponse(path)
    except (ValueError, StopIteration):
        return JSONResponse({'error': '원본 페이지 미리보기가 없습니다.'}, status_code=404)


def _registered_video_path(rel: str) -> Path:
    from .common import within_root
    if not rel:
        raise ValueError('파일 경로가 비어 있습니다.')
    corpus_obj = web_search.corpus()
    video_files = getattr(corpus_obj, 'video_files', None)
    if video_files is not None:
        if rel not in video_files:
            raise ValueError('인덱스에 등록되지 않은 영상입니다.')
    elif not any(r.get('file') == rel and r.get('kind') in ('video', 'audio', 'transcript') for r in corpus_obj.records):
        raise ValueError('인덱스에 등록되지 않은 영상입니다.')
    path = within_root(rel)
    if path.suffix.lower() not in VIDEO_EXTS or not path.is_file():
        raise ValueError('지원하지 않거나 존재하지 않는 영상 파일입니다.')
    return path


async def video_frame_endpoint(request):
    from .media import video_frame
    try:
        rel = request.query_params.get('file', '')
        _registered_video_path(rel)
        start = float(request.query_params.get('start', '0') or 0)
        end = float(request.query_params.get('end', str(start)) or start)
        payload = await run_in_threadpool(video_frame, {'file': rel, 'start': start, 'end': end})
        if not payload:
            raise ValueError('프레임을 추출하지 못했습니다.')
        return Response(payload, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=300'})
    except (ValueError, TypeError):
        return JSONResponse({'error': '영상 프레임을 불러올 수 없습니다.'}, status_code=404)


async def video_stream_endpoint(request):
    try:
        rel = request.query_params.get('file', '')
        path = _registered_video_path(rel)
        mime = mimetypes.guess_type(path.name)[0] or 'video/mp4'
        return FileResponse(path, media_type=mime)
    except ValueError:
        return JSONResponse({'error': '원본 영상을 찾을 수 없습니다.'}, status_code=404)


def create_app(dist):
    from .ebook_http import routes as ebook_routes
    from .studio_http import routes as studio_routes
    from .office_ppt import routes as office_routes
    dist=Path(dist)
    async def health(request):
        from uuid import NAMESPACE_URL, uuid5
        return JSONResponse({'service': 'LocalStudyAI Studio',
                             'installation': str(uuid5(NAMESPACE_URL, dist.resolve().as_uri()))})

    async def index(request):
        return FileResponse(dist/'index.html', headers={'Cache-Control': 'no-cache'})
    app=Starlette(routes=[Route('/api/studio/health',health),
        Route('/api/auth/status',auth_status),Route('/api/auth/login',auth_login,methods=['POST']),
        Route('/api/auth/logout',auth_logout,methods=['POST']),
        *ebook_routes(),*studio_routes(),*office_routes(),
        Route('/api/bootstrap',bootstrap),Route('/api/models',model_list),
        Route('/api/library',library),Route('/api/chat',chat,methods=['POST']),Route('/api/preview',source_preview),
        Route('/api/video-frame',video_frame_endpoint),Route('/api/video',video_stream_endpoint),
        Mount('/assets',StaticFiles(directory=dist/'assets')),Mount('/fonts',StaticFiles(directory=dist/'fonts')),
        Route('/{path:path}',index)])
    async def guard_middleware(request,call_next):
        token = _auth_token()
        if not token:
            host=request.headers.get('host','').split(':')[0]
            origin=request.headers.get('origin')
            allowed={f'http://{h}:{p}' for h in ('127.0.0.1','localhost') for p in (8501,8515)}
            if host not in ('127.0.0.1','localhost','testserver') or (origin and origin not in allowed):
                return JSONResponse({'error':'로컬 앱에서만 접근할 수 있습니다.'},status_code=403)
        elif request.url.path.startswith('/api/') and request.url.path not in (
            '/api/studio/health', '/api/auth/status', '/api/auth/login', '/api/auth/logout'
        ):
            if not _is_authenticated(request):
                return JSONResponse({'error': '로그인이 필요합니다.', 'auth_required': True}, status_code=401)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        return response
    from starlette.middleware.base import BaseHTTPMiddleware
    app.add_middleware(BaseHTTPMiddleware,dispatch=guard_middleware)
    return app
