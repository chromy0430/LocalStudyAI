"""Opt-in real local-model checks; synthetic fixtures only, isolated from app data."""
import io
import json
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import store, extract, exams, models, pdf
from backend.api import new_source
from PIL import Image, ImageDraw, ImageFont
import pymupdf
import cv2
import numpy as np

OUT=store.APP/'artifacts'
store.DATA=OUT/'live-data'
store.init()
REPORT={'synthetic_fixtures':True,'checks':[],'model':'qwen3-vl:4b-instruct'}
MODEL=REPORT['model']


def record(name,operation):
    start=time.monotonic()
    try:
        result=operation()
        REPORT['checks'].append({'name':name,'status':'passed','seconds':round(time.monotonic()-start,2),'result':result})
        print(name,'PASS',flush=True)
        return result
    except Exception as exc:
        REPORT['checks'].append({'name':name,'status':'failed','seconds':round(time.monotonic()-start,2),'error':str(exc)})
        print(name,'FAIL',str(exc),flush=True)
    finally:
        (OUT/'live-report.json').write_text(json.dumps(REPORT,ensure_ascii=False,indent=2),encoding='utf-8')


def ingest(kind,name,content,visual=True):
    source_id=store.uid()
    relative='uploads/'+source_id+Path(name).suffix
    (store.DATA/relative).write_bytes(content)
    new_source(source_id,name,kind,relative)
    extract.ingest(source_id,MODEL,visual,lambda x:print(x,flush=True))
    rows=store.segments([source_id])
    assert rows and all(r['vector'] for r in rows)
    return {'source_id':source_id,'segments':len(rows),'first_text':rows[0]['text'][:350]}


def main():
    record('model_capabilities',models.catalog)
    note=('광합성은 빛에너지를 화학 에너지로 전환하는 과정이다. 식물은 이산화 탄소와 물을 사용하여 포도당과 산소를 만든다. '
          '식물 세포의 엽록체에서 광합성이 일어난다. 엽록소는 빛을 흡수한다. '
          '세포 호흡은 포도당을 분해하여 생명 활동에 필요한 에너지를 얻는 과정이다. '
          '물의 상태 변화에서 융해는 고체가 액체로 변하는 현상이고, 응고는 액체가 고체로 변하는 현상이다.')
    text_result=record('note_embedding',lambda:ingest('text','검증용 생명과학 노트.txt',note.encode('utf-8')))
    font=ImageFont.truetype(str(store.APP/'frontend/public/fonts/Pretendard-Regular.ttf'),32)
    image=Image.new('RGB',(1100,600),'white');draw=ImageDraw.Draw(image)
    draw.text((45,35),'검증용 학습 자료 · 광합성',font=font,fill='black')
    for i,line in enumerate(['광합성: 빛에너지를 화학 에너지로 전환한다.',
                             '식물은 이산화 탄소와 물을 사용한다.',
                             '광합성의 생성물은 포도당과 산소이다.',
                             '엽록체에서 광합성이 일어난다.']):
        draw.text((45,120+i*70),line,font=font,fill='black')
    buff=io.BytesIO();image.save(buff,'PNG');image_bytes=buff.getvalue()
    (OUT/'synthetic-study.png').write_bytes(image_bytes)
    image_result=record('image_vision_embedding',lambda:ingest('image','검증용 광합성.png',image_bytes))
    doc=pymupdf.open();page=doc.new_page(width=550,height=300);page.insert_image(page.rect,stream=image_bytes)
    scan_bytes=doc.tobytes();doc.close()
    record('scanned_pdf_vision_embedding',lambda:ingest('pdf','검증용 스캔.pdf',scan_bytes))
    doc=pymupdf.open();page=doc.new_page();page.insert_text((40,60),
        'Photosynthesis transforms light energy into chemical energy. Plants use carbon dioxide and water.')
    text_pdf=doc.tobytes();doc.close()
    record('text_pdf_embedding',lambda:ingest('pdf','검증용 본문.pdf',text_pdf,False))
    video_path=OUT/'synthetic-study.mp4'
    writer=cv2.VideoWriter(str(video_path),cv2.VideoWriter_fourcc(*'mp4v'),5,(1100,600))
    frame=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2BGR)
    for _ in range(15):writer.write(frame)
    writer.release()
    record('video_visual_embedding_no_audio',lambda:ingest('video','검증용 무음 영상.mp4',video_path.read_bytes()))
    if text_result:
        def generate():
            spec=exams.settings({'source_ids':[text_result['source_id']],'count':2,'model':MODEL,
                                'title':'과학탐구 영역','subject':'통합과학','topic':'광합성','paper':'A4'})
            exam_id=store.uid()
            exams.generate(exam_id,spec,lambda x:print(x,flush=True))
            exam=store.read_exam(exam_id)
            (OUT/'generated-exam.json').write_text(json.dumps(exam,ensure_ascii=False,indent=2),encoding='utf-8')
            for answers,name in [(False,'sample-exam'),(True,'sample-answers')]:
                data=pdf.render(exam,answers)
                (OUT/(name+'.pdf')).write_bytes(data)
                with pymupdf.open(stream=data,filetype='pdf') as document:
                    document[0].get_pixmap(matrix=pymupdf.Matrix(1.5,1.5)).save(OUT/(name+'.png'))
            return {'exam_id':exam_id,'questions':len(exam['questions'])}
        record('grounded_generation_and_pdf',generate)
    record('youtube_public_captions',lambda:{'segments':len(extract.youtube('https://www.youtube.com/watch?v=aircAruvnKk',lambda x:print(x,flush=True)))})


if __name__=='__main__':main()
