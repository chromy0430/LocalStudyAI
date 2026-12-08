import json
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote
from starlette.applications import Starlette
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from . import store, models, extract, jobs, exams, pdf, source_deletion

MAX_UPLOAD = 100 * 1024 * 1024


async def guarded(operation, *args):
    try:
        return JSONResponse(await run_in_threadpool(operation, *args))
    except (ValueError, RuntimeError, TypeError, KeyError) as exc:
        return JSONResponse({'error':str(exc)}, status_code=400)
    except Exception:
        return JSONResponse({'error':'요청을 처리하지 못했습니다. 입력 내용과 앱 실행 상태를 확인하세요.'}, status_code=500)


async def payload(request):
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body)>1000000:
            raise ValueError('입력 내용은 1MB 이하로 나눠 주세요.')
    result = json.loads(body)
    if not isinstance(result,dict):
        raise ValueError('올바른 입력 형식이 아닙니다.')
    return result


async def listing(request):
    return await guarded(lambda: {**store.list_all(), 'can_delete_sources': True})


async def model_list(request):
    return await guarded(lambda: {
        'models': models.catalog(),
        'embedding_model': models.EMBED_MODEL,
        'gemini_configured': models.has_gemini_key(),
    })


async def gemini_key(request):
    try:
        data = await payload(request)
        key = data.get('api_key', '')
        if not isinstance(key, str):
            raise ValueError('올바른 키 형식이 아닙니다.')
        saved = await run_in_threadpool(models.save_gemini_key, key)
        return JSONResponse({'configured': saved})
    except (ValueError, RuntimeError, TypeError) as exc:
        return JSONResponse({'error': str(exc)}, status_code=400)


def new_source(source_id, title, kind, path='', url=''):
    with store.db() as con:
        con.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?)',
                    (source_id,title[:180],kind,path,url,'new','',store.now()))


async def upload(request):
    source_id, relative = store.uid(), ''
    try:
        name = Path(unquote(request.headers.get('x-filename','file'))).name
        suffix = Path(name).suffix.lower()
        if suffix not in extract.EXTENSIONS:
            raise ValueError('PDF·PNG·JPG·WEBP·MP4·MOV·MKV·WEBM·TXT·MD 파일을 추가하세요.')
        relative = 'uploads/'+source_id+suffix
        target = store.DATA/relative
        size = 0
        with target.open('wb') as file:
            async for part in request.stream():
                size += len(part)
                if size>MAX_UPLOAD:
                    raise ValueError('파일은 100MB 이하로 나눠 주세요.')
                file.write(part)
        if not size:
            raise ValueError('빈 파일은 추가할 수 없습니다.')
        new_source(source_id,name,extract.EXTENSIONS[suffix],relative)
        return JSONResponse({'source_id':source_id})
    except (ValueError,OSError) as exc:
        if relative:
            (store.DATA/relative).unlink(missing_ok=True)
        return JSONResponse({'error':str(exc)},status_code=400)


async def add_text(request):
    try:
        data = await payload(request)
        title, text, url = data.get('title',''), data.get('text',''), data.get('url','')
        if any(not isinstance(x,str) for x in (title,text,url)) or not title.strip() or len(title)>180:
            raise ValueError('자료 제목을 1~180자로 입력하세요.')
        source_id = store.uid()
        if url:
            video_id=extract.youtube_id(url)
            new_source(source_id,title,'youtube',url='https://www.youtube.com/watch?v='+video_id)
        else:
            if not text.strip() or len(text)>300000:
                raise ValueError('노트를 1~300,000자로 입력하세요.')
            relative='uploads/'+source_id+'.txt'
            (store.DATA/relative).write_text(text,encoding='utf-8')
            new_source(source_id,title,'text',relative)
        return JSONResponse({'source_id':source_id})
    except (ValueError,TypeError) as exc:
        return JSONResponse({'error':str(exc)},status_code=400)


async def delete_sources(request):
    source_id = request.path_params.get('source_id')
    try:
        ids = [source_id] if source_id else (await payload(request)).get('source_ids')
        result = await run_in_threadpool(source_deletion.remove, ids, entire_library=source_id is None)
        return JSONResponse(result)
    except source_deletion.SourceConflict as exc:
        return JSONResponse({'error':str(exc)}, status_code=409)
    except KeyError:
        return JSONResponse({'error':'이미 삭제된 자료입니다.'}, status_code=404)
    except (TypeError, ValueError) as exc:
        return JSONResponse({'error':str(exc)}, status_code=400)


async def detail(request):
    source_id=request.path_params['source_id']
    return await guarded(lambda: {'source':store.source(source_id),
                        'segments':[store.public_segment(r) for r in store.segments([source_id])]})


async def process(request):
    try:
        data=await payload(request)
        source_id=request.path_params['source_id']
        store.source(source_id)
        model=data.get('model','')
        method=data.get('method','ocr');rotation=data.get('rotation','auto')
        if method not in ('ocr','ocr_fast','vision') or rotation not in ('auto','0','90','180','270'):
            raise ValueError('인식 방식과 사진 방향을 확인하세요.')
        if type(data.get('visual',True)) is not bool:
            raise ValueError('시각 자료 인식 설정이 올바르지 않습니다.')
        operation = (lambda report: extract.index_source(source_id,report)) if data.get('embed_only') else (
                    lambda report: extract.ingest(source_id,model,data.get('visual',True),report,method,rotation))
        return JSONResponse(jobs.start('embed' if data.get('embed_only') else 'import',source_id,operation))
    except (ValueError,TypeError) as exc:
        return JSONResponse({'error':str(exc)},status_code=400)


async def edit_segment(request):
    try:
        data=await payload(request)
        text=data.get('text')
        if not isinstance(text,str) or not text.strip() or len(text)>2000:
            raise ValueError('문단은 1~2,000자로 수정하세요.')
        with store.db() as con:
            row=con.execute('SELECT source_id FROM segments WHERE id=?',(request.path_params['segment_id'],)).fetchone()
            if not row:
                raise ValueError('문단을 찾을 수 없습니다.')
            if con.execute("SELECT 1 FROM jobs WHERE target=? AND state IN ('queued','running')",(row['source_id'],)).fetchone():
                raise ValueError('처리가 끝난 뒤 내용을 수정하세요.')
            con.execute('UPDATE segments SET text=?,vector=NULL,embedding_model=NULL WHERE id=?',(text.strip(),request.path_params['segment_id']))
            con.execute("UPDATE sources SET status='edited',message='수정한 자료를 다시 임베딩하세요.' WHERE id=?",(row['source_id'],))
        return JSONResponse({'saved':True})
    except (ValueError,TypeError) as exc:
        return JSONResponse({'error':str(exc)},status_code=400)


async def original(request):
    try:
        source=store.source(request.path_params['source_id'])
        if not source['path']:
            raise ValueError('유튜브 자료는 원본 영상 링크로 확인하세요.')
        return FileResponse(store.asset(source['path']),filename=source['title'],content_disposition_type='inline')
    except ValueError as exc:
        return JSONResponse({'error':str(exc)},status_code=404)


async def image(request):
    try:
        with store.db() as con:
            row=con.execute('SELECT image FROM segments WHERE id=?',(request.path_params['segment_id'],)).fetchone()
        if not row or not row['image']:
            raise ValueError('이미지가 없습니다.')
        return FileResponse(store.asset(row['image']),media_type='image/jpeg')
    except ValueError as exc:
        return JSONResponse({'error':str(exc)},status_code=404)


async def create_exam(request):
    try:
        data=await payload(request)
        spec=await run_in_threadpool(exams.settings,data)
        exam_id=store.uid()
        return JSONResponse(jobs.start('exam',exam_id,lambda report:exams.generate(exam_id,spec,report),source_ids=spec['source_ids']))
    except (ValueError,RuntimeError,TypeError) as exc:
        return JSONResponse({'error':str(exc)},status_code=400)


async def exam_detail(request):
    if request.method=='PATCH':
        from .revision import revise
        try:data=await payload(request)
        except (ValueError,TypeError):return JSONResponse({'error':'수정 내용을 확인하세요.'},status_code=400)
        return await guarded(revise,request.path_params['exam_id'],data)
    return await guarded(store.read_exam,request.path_params['exam_id'])


async def export(request):
    try:
        exam=store.read_exam(request.path_params['exam_id'])
        answers=request.query_params.get('answers')=='1'
        data=await run_in_threadpool(pdf.render,exam,answers)
        if request.query_params.get('preview')=='1':
            import pymupdf
            with pymupdf.open(stream=data,filetype='pdf') as document:
                page=int(request.query_params.get('page','1'))
                if not 1<=page<=len(document):raise ValueError('존재하지 않는 페이지입니다.')
                image=document[page-1].get_pixmap(matrix=pymupdf.Matrix(1.3,1.3)).tobytes('png')
                return Response(image,media_type='image/png',headers={'X-Page-Count':str(len(document))})
        return Response(data,media_type='application/pdf',headers={'Content-Disposition':
                        'inline; filename="'+('answers' if answers else 'exam')+'.pdf"'})
    except (ValueError,RuntimeError) as exc:
        return JSONResponse({'error':str(exc)},status_code=400)


@asynccontextmanager
async def lifespan(app):
    store.init()
    yield


def create_app():
    routes=[Route('/api/workspace',listing),Route('/api/models',model_list),Route('/api/gemini-key',gemini_key,methods=['POST']),
            Route('/api/upload',upload,methods=['POST']),Route('/api/sources',add_text,methods=['POST']),
            Route('/api/sources',delete_sources,methods=['DELETE']),
            Route('/api/sources/{source_id}',delete_sources,methods=['DELETE']),Route('/api/sources/{source_id}',detail),Route('/api/sources/{source_id}/process',process,methods=['POST']),
            Route('/api/sources/{source_id}/original',original),Route('/api/segments/{segment_id}',edit_segment,methods=['PATCH']),
            Route('/api/segments/{segment_id}/image',image),Route('/api/exams',create_exam,methods=['POST']),
            Route('/api/exams/{exam_id}',exam_detail,methods=['GET','PATCH']),Route('/api/exams/{exam_id}/pdf',export)]
    dist=store.APP/'frontend/dist'
    if dist.is_dir():
        routes.append(Mount('/',StaticFiles(directory=dist,html=True)))
    app=Starlette(routes=routes,lifespan=lifespan)
    async def local_only(request,call_next):
        host=request.headers.get('host','').split(':')[0]
        origin=request.headers.get('origin')
        allowed={f'http://{h}:{p}' for h in ('127.0.0.1','localhost') for p in (8520,8521)}
        if host not in ('127.0.0.1','localhost','testserver') or (origin and origin not in allowed):
            return JSONResponse({'error':'이 앱은 로컬 PC에서만 사용할 수 있습니다.'},status_code=403)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
        return response
    app.add_middleware(BaseHTTPMiddleware,dispatch=local_only)
    return app
