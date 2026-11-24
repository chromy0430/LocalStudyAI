"""Loopback-only HTTP adapter; original RAG/indexing implementations stay in place."""
import json
import time
import threading
from pathlib import Path
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse, FileResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .experts import EXPERTS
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


def validated(data):
    if not isinstance(data,dict): raise ValueError('올바른 질문 요청이 아닙니다.')
    question=data.get('question','')
    if not isinstance(question,str) or not question.strip() or len(question)>8000:
        raise ValueError('질문을 1~8,000자로 입력해 주세요.')
    data={**data,'question':question.strip()}
    if type(data.get('count',6)) is not int or not 1<=data.get('count',6)<=15:
        raise ValueError('검색 결과 개수는 1~15개여야 합니다.')
    data['count']=data.get('count',6)
    if any(type(data.get(name,False)) is not bool for name in ('generate','review')):
        raise ValueError('실행 설정이 올바르지 않습니다.')
    if data.get('search_mode','semantic') not in ('semantic','keyword'): raise ValueError('검색 방식이 올바르지 않습니다.')
    if data.get('expert',next(iter(EXPERTS))) not in EXPERTS: raise ValueError('작업 모드가 올바르지 않습니다.')
    if data.get('provider','ollama') not in ('ollama','gemini'): raise ValueError('제공자가 올바르지 않습니다.')
    if not isinstance(data.get('types',[]),list) or any(t not in ('pdf','video','code','document') for t in data.get('types',[])):
        raise ValueError('자료 유형이 올바르지 않습니다.')
    if not isinstance(data.get('attachment',''),str) or len(data.get('attachment',''))>16000:
        raise ValueError('첨부 텍스트는 16,000자 이하여야 합니다.')
    return data


async def bootstrap(request):
    return JSONResponse({'experts':[{'value':key,'label':key,'description':value.description} for key,value in EXPERTS.items()],
                         'app':'LocalStudyAI Studio','interface':'Astryx','read_only_index':True})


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


def events(payload):
    def event(kind,**values): return json.dumps({'type':kind,**values},ensure_ascii=False)+'\n'
    try:
        yield event('status',message='저장된 자료를 검색하고 있습니다…')
        hits=web_search.retrieve(payload)
        yield event('sources',sources=hits)
        if payload.get('generate'):
            provider=payload.get('provider','ollama');model=payload.get('model','')
            if model not in models(provider)['models']:raise ValueError('실제 조회된 답변 모델을 선택해 주세요.')
            expert=payload.get('expert',next(iter(EXPERTS)))
            system,user=make_prompt(payload['question'],hits,hits,expert,payload.get('attachment',''))
            key=get_gemini_api_key() if provider=='gemini' else ''
            from .media import reference_images
            images,labels=reference_images(hits,hits,maximum=2)
            user+='\n'+'\n'.join(labels)
            for text in stream_answer('Gemini API' if provider=='gemini' else 'Ollama (로컬)',model,system,user,images,gemini_key=key):
                yield event('delta',text=text)
        else:
            yield event('delta',text=f'관련 자료 {len(hits)}개를 찾았습니다. 오른쪽 출처 패널에서 원문을 확인해 주세요.' if hits else '검색 조건에 맞는 자료를 찾지 못했습니다. 검색어 또는 자료 종류를 바꿔 보세요.')
        yield event('done')
    except (ValueError,RuntimeError) as exc:
        yield event('error',message=str(exc));yield event('done')
    except Exception:
        yield event('error',message='검색 또는 응답 처리에 실패했습니다. 로컬 모델 캐시와 서버 로그를 확인하세요. 기존 자료는 변경하지 않았습니다.')
        yield event('done')


async def chat(request):
    try:
        if int(request.headers.get('content-length','0'))>100000:raise ValueError('요청이 너무 큽니다.')
        payload=validated(await request.json())
    except (ValueError,TypeError):
        return JSONResponse({'error':'질문, 첨부 길이 또는 검색 설정이 올바르지 않습니다.'},status_code=400)
    return StreamingResponse(events(payload),media_type='application/x-ndjson',headers={'Cache-Control':'no-store'})


async def source_preview(request):
    from .common import within_root
    from .media import find_preview
    try:
        rel=request.query_params.get('file','')
        rows=web_search.corpus().records
        row=next(r for r in rows if r.get('file')==rel and str(r.get('page',''))==request.query_params.get('page',''))
        preview=find_preview(row,rows)
        if not preview:raise ValueError()
        path=Path(preview).resolve()
        from .common import ROOT
        if not path.is_relative_to(ROOT):raise ValueError()
        return FileResponse(path)
    except (ValueError,StopIteration):return JSONResponse({'error':'원본 페이지 미리보기가 없습니다.'},status_code=404)


def create_app(dist):
    from .ebook_http import routes as ebook_routes
    dist=Path(dist)
    async def health(request):
        from uuid import NAMESPACE_URL, uuid5
        return JSONResponse({'service': 'LocalStudyAI Studio',
                             'installation': str(uuid5(NAMESPACE_URL, dist.resolve().as_uri()))})

    async def index(request):
        return FileResponse(dist/'index.html', headers={'Cache-Control': 'no-cache'})
    app=Starlette(routes=[Route('/api/studio/health',health),*ebook_routes(),Route('/api/bootstrap',bootstrap),Route('/api/models',model_list),
        Route('/api/library',library),Route('/api/chat',chat,methods=['POST']),Route('/api/preview',source_preview),
        Mount('/assets',StaticFiles(directory=dist/'assets')),Mount('/fonts',StaticFiles(directory=dist/'fonts')),
        Route('/{path:path}',index)])
    async def local_only(request,call_next):
        host=request.headers.get('host','').split(':')[0]
        origin=request.headers.get('origin')
        allowed={f'http://{h}:{p}' for h in ('127.0.0.1','localhost') for p in (8501,8515)}
        if host not in ('127.0.0.1','localhost','testserver') or (origin and origin not in allowed):
            return JSONResponse({'error':'로컬 앱에서만 접근할 수 있습니다.'},status_code=403)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        return response
    from starlette.middleware.base import BaseHTTPMiddleware
    app.add_middleware(BaseHTTPMiddleware,dispatch=local_only)
    return app
