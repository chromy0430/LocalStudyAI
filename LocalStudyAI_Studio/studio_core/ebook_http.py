"""Local ebook HTTP routes. All index operations are read-only."""
import json
from starlette.routing import Route
from starlette.responses import JSONResponse,FileResponse,Response
from starlette.concurrency import run_in_threadpool
from . import ebooks,ebook_sources,ebook_metadata,ebook_workspace


async def guarded(operation,*args):
    try:return JSONResponse(await run_in_threadpool(operation,*args))
    except (ValueError,RuntimeError,TypeError,KeyError) as exc:return JSONResponse({'error':str(exc)},status_code=400)
    except Exception:return JSONResponse({'error':'전자책 작업을 완료하지 못했습니다. 원본 자료는 변경하지 않았습니다.'},status_code=500)


async def payload(request):
    if int(request.headers.get('content-length','0'))>1500000:raise ValueError('요청이 너무 큽니다.')
    data=await request.json()
    if not isinstance(data,dict):raise ValueError('올바른 요청이 아닙니다.')
    return data


async def books(request):
    if request.method=='GET':return await guarded(lambda:{'projects':ebook_workspace.listing(),'engine':ebooks.status()})
    try:data=await payload(request)
    except (ValueError,TypeError):return JSONResponse({'error':'전자책 설정을 확인하세요.'},status_code=400)
    def create():
        metadata=ebook_metadata.normalize(data.get('metadata',{}))
        result=ebooks.create(keyword=data.get('keyword',''),selections=data.get('selections',[]),**metadata)
        return ebook_workspace.project(result['book_id'])
    return await guarded(create)


async def find(request):
    def search():
        from .web_search import corpus
        return ebook_sources.find_sources(request.query_params.get('keyword',''),10,
                        int(request.query_params.get('offset',0)),corpus().records)
    return await guarded(search)


async def read(request):return await guarded(ebook_workspace.project,request.path_params['book_id'])


async def metadata(request):
    try:data=await payload(request)
    except (ValueError,TypeError):return JSONResponse({'error':'표지 입력을 확인하세요.'},status_code=400)
    return await guarded(lambda:(ebook_metadata.update(request.path_params['book_id'],data),ebook_workspace.project(request.path_params['book_id']))[1])


async def chapters(request):
    try:data=await payload(request)
    except (ValueError,TypeError):return JSONResponse({'error':'원고를 확인하세요.'},status_code=400)
    def save():
        book_id=request.path_params['book_id']
        with ebooks.LOCK:
            current=ebook_workspace.project(book_id)
            submitted=data.get('chapters')
            if current['chapters'] and submitted==current['chapters']:
                return current
            ebooks.save(book_id,submitted)
            return ebook_workspace.project(book_id)
    return await guarded(save)


async def generate(request):
    try:data=await payload(request)
    except (ValueError,TypeError):return JSONResponse({'error':'집필 설정을 확인하세요.'},status_code=400)
    book_id=request.path_params['book_id']
    if data.get('method')=='excerpt':return await guarded(ebook_workspace.excerpt_chapters,book_id)
    return await guarded(ebook_workspace.draft,book_id,data.get('provider',''),data.get('model',''),data.get('count',4),data.get('instructions',''))


async def export(request):return await guarded(ebooks.export,request.path_params['book_id'])


async def download(request):
    try:
        book_id=request.path_params['book_id']
        if request.query_params.get('format')=='report':
            report=ebooks.book_path(book_id)/'gate-report.json'
            if not report.is_file():raise ValueError('아직 생성된 검사 결과가 없습니다.')
            return FileResponse(report,media_type='application/json',filename='ebook-quality-report.json')
        if request.query_params.get('format')=='markdown':
            project=ebooks.read(book_id)
            return Response('\n\n'.join(ch['body'] for ch in project['chapters']),media_type='text/markdown',
                            headers={'Content-Disposition':'attachment; filename="ebook-manuscript.md"'})
        path=ebook_metadata.ready_pdf(book_id)
        if not path:return JSONResponse({'error':'현재 표기와 원고로 PDF를 다시 만들어 주세요.'},status_code=409)
        return FileResponse(path,media_type='application/pdf',filename='ebook.pdf')
    except ValueError as exc:return JSONResponse({'error':str(exc)},status_code=404)


async def cover(request):
    def render():
        import pymupdf
        path=ebook_metadata.ready_pdf(request.path_params['book_id'])
        if not path:raise ValueError('현재 표기로 PDF를 먼저 만들어 주세요.')
        with pymupdf.open(path) as pdf:return pdf[0].get_pixmap(matrix=pymupdf.Matrix(1.4,1.4)).tobytes('png')
    try:return Response(await run_in_threadpool(render),media_type='image/png',headers={'Cache-Control':'no-store'})
    except ValueError as exc:return JSONResponse({'error':str(exc)},status_code=409)


def routes():
    return [Route('/api/ebooks',books,methods=['GET','POST']),Route('/api/ebooks/find',find),
            Route('/api/ebooks/{book_id}',read),Route('/api/ebooks/{book_id}/metadata',metadata,methods=['POST']),
            Route('/api/ebooks/{book_id}/chapters',chapters,methods=['POST']),
            Route('/api/ebooks/{book_id}/generate',generate,methods=['POST']),
            Route('/api/ebooks/{book_id}/export',export,methods=['POST']),
            Route('/api/ebooks/{book_id}/cover',cover),
            Route('/api/ebooks/{book_id}/download',download)]
