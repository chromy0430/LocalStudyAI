import json
import sys
import traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import store,models,exams,pdf
store.DATA=store.APP/'artifacts/live-data'
source=next(x for x in store.list_all()['sources'] if x['kind']=='text')
original=models.complete
original_call=models.call
def capture_call(path,*args,**kwargs):
    result=original_call(path,*args,**kwargs)
    if path=='/api/chat':
        (store.APP/'artifacts/raw-generation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
models.call=capture_call
counter=0
def capture(*args,**kwargs):
    global counter
    result=original(*args,**kwargs);counter+=1
    (store.APP/f'artifacts/generation-attempt-{counter}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
models.complete=capture
spec=exams.settings({'source_ids':[source['id']],'count':2,'model':'qwen3-vl:4b-instruct','title':'과학탐구 영역','subject':'통합과학','topic':'광합성','paper':'A4'})
try:
    exam_id=store.uid();exams.generate(exam_id,spec,print)
    exam=store.read_exam(exam_id)
    (store.APP/'artifacts/generated-exam.json').write_text(json.dumps(exam,ensure_ascii=False,indent=2),encoding='utf-8')
    import pymupdf
    for answers,name in [(False,'sample-exam'),(True,'sample-answers')]:
        data=pdf.render(exam,answers);(store.APP/f'artifacts/{name}.pdf').write_bytes(data)
        with pymupdf.open(stream=data,filetype='pdf') as doc:doc[0].get_pixmap(matrix=pymupdf.Matrix(1.5,1.5)).save(store.APP/f'artifacts/{name}.png')
    print('PASS',exam_id)
except Exception:
    traceback.print_exc()
