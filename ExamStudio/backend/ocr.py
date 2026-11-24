"""Local Korean OCR. Preserve geometry and uncertainty, never generate missing text."""
import io
import os
import re
from functools import lru_cache
from threading import RLock
import numpy as np
from PIL import Image
from . import store
from .text_units import split_text

LOCK=RLock()
LOW_SCORE=.8


@lru_cache(maxsize=1)
def engine():
    os.environ['PADDLE_PDX_CACHE_HOME']=str(store.DATA/'models/paddleocr')
    from paddleocr import PaddleOCR
    return PaddleOCR(use_doc_orientation_classify=True,use_doc_unwarping=False,
        use_textline_orientation=False,device='cpu',enable_mkldnn=False,cpu_threads=4,
        text_detection_model_name='PP-OCRv5_server_det',
        text_recognition_model_name='korean_PP-OCRv5_mobile_rec',
        text_det_limit_side_len=2300,text_det_limit_type='max',text_rec_score_thresh=0.0)


def columns(lines,width,height):
    """Split only when two substantial text groups leave a consistent central gutter."""
    if width/height<1.15 or len(lines)<12:return [('전체',lines)]
    candidates=[]
    for fraction in np.linspace(.4,.6,17):
        cut=width*fraction
        left=[x for x in lines if x['box'][2]<=cut]
        right=[x for x in lines if x['box'][0]>=cut]
        crossing=len(lines)-len(left)-len(right)
        if min(len(left),len(right))>=5 and crossing/len(lines)<.12:
            candidates.append((crossing,abs(fraction-.5),cut))
    if not candidates:return [('전체',lines)]
    cut=min(candidates)[2]
    return [('왼쪽',[x for x in lines if (x['box'][0]+x['box'][2])/2<cut]),
            ('오른쪽',[x for x in lines if (x['box'][0]+x['box'][2])/2>=cut])]


def reading_rows(lines):
    """Combine fragments on one baseline, including handwritten fill-in answers."""
    rows=[]
    for line in sorted(lines,key=lambda x:(x['box'][1]+x['box'][3])/2):
        center=(line['box'][1]+line['box'][3])/2
        height=line['box'][3]-line['box'][1]
        if rows and abs(center-rows[-1]['center'])<.45*max(height,rows[-1]['height']):
            rows[-1]['lines'].append(line)
        else:rows.append({'center':center,'height':height,'lines':[line]})
    output=[]
    for row in rows:
        parts=sorted(row['lines'],key=lambda x:x['box'][0])
        text=' '.join(x['text'] for x in parts)
        scores=[x['score'] for x in parts]
        output.append({'text':text,'score':min(scores),'center':row['center'],'height':row['height']})
    return output


def make_segments(lines,width,height,locator,preview,angle):
    segments=[]
    for region,group in columns(lines,width,height):
        ordered=reading_rows(group);blocks=[];block=[]
        for row in ordered:
            new_question=bool(re.match(r'^\s*(?:\[\d{1,3}(?:[-~–]\d{1,3})?\]|\d{1,3}[.)])',row['text']))
            gap=bool(block and row['center']-block[-1]['center']>2.5*max(row['height'],block[-1]['height']))
            if block and (new_question or gap or sum(len(x['text']) for x in block)>900):
                blocks.append(block);block=[]
            block.append(row)
        if block:blocks.append(block)
        for block in blocks:
            uncertain=[x['text'] for x in block if x['score']<LOW_SCORE]
            text='\n'.join(x['text'] for x in block)
            for piece in split_text(text):
                segments.append({'text':piece,'image':preview,'locator':{
                    **locator,'mode':'korean_ocr','region':region,'rotation':angle,
                    'ocr_score':round(sum(x['score'] for x in block)/len(block),3),
                    'uncertain_lines':uncertain,'reviewed':False}})
    return segments


def transcribe(payload,source_id,locator,progress,rotation='auto'):
    if rotation not in ('auto','0','90','180','270'):
        raise ValueError('사진 방향은 자동·0·90·180·270도 중에서 선택하세요.')
    with Image.open(io.BytesIO(payload)) as original:
        if original.width*original.height>40_000_000:
            raise ValueError('사진은 4천만 화소 이하로 나누어 주세요.')
        # Some phone exports contain already-rotated pixels with stale EXIF.
        # Judge text orientation, rather than rotating again based solely on EXIF.
        image=original.convert('RGB')
    if rotation!='auto':image=image.rotate(-int(rotation),expand=True)
    arr=np.asarray(image)[:,:,::-1].copy()
    progress('한국어 OCR로 원문을 읽고 있습니다. 첫 실행에는 인식 모델을 준비합니다.')
    with LOCK:
        result=next(iter(engine().predict(arr,use_doc_orientation_classify=rotation=='auto')))
    processed=result['doc_preprocessor_res']['output_img']
    angle=result['doc_preprocessor_res'].get('angle',0)
    if rotation!='auto':angle=int(rotation)
    lines=[]
    for text,score,box in zip(result['rec_texts'],result['rec_scores'],result['rec_boxes'],strict=True):
        text=text.strip()
        if text:
            lines.append({'text':text,'score':float(score),'box':[float(x) for x in box]})
    readable=sum(len(x['text']) for x in lines if x['score']>=LOW_SCORE)
    if readable<30:
        raise ValueError('읽을 수 있는 글자가 부족합니다. 사진 방향·해상도를 확인하거나 그림 설명 모드를 선택하세요.')
    preview=f'previews/{source_id}-ocr-{store.uid()}.jpg'
    im=Image.fromarray(processed[:,:,::-1]);im.thumbnail((1800,1800));im.save(store.DATA/preview,quality=92)
    height,width=processed.shape[:2]
    return make_segments(lines,width,height,locator,preview,int(angle))
