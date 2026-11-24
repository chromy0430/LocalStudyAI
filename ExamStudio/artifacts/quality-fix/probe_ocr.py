import os,sys,json,time
from pathlib import Path
root=Path(__file__).resolve().parents[2]
os.environ['PADDLE_PDX_CACHE_HOME']=str(root/'data/models/paddleocr')
os.environ['PYTHONUTF8']='1'
from paddleocr import PaddleOCR
from PIL import Image
import numpy as np
started=time.monotonic()
ocr=PaddleOCR(use_doc_orientation_classify=True,
             use_doc_unwarping=False,use_textline_orientation=False,device='cpu',
             enable_mkldnn=False,cpu_threads=4,text_detection_model_name='PP-OCRv5_server_det',
             text_recognition_model_name='korean_PP-OCRv5_mobile_rec',
             text_det_limit_side_len=2300,text_det_limit_type='max',text_rec_score_thresh=0.0)
path=root/'data/uploads/af9a8499c32e4b7984ef72b496b4c352.jpg'
with Image.open(path) as im:
    arr=np.asarray(im.convert('RGB'))[:,:,::-1].copy()
results=[]
for r in ocr.predict(arr):
    out={'texts':r['rec_texts'],'scores':[float(x) for x in r['rec_scores']],
         'boxes':np.asarray(r['rec_boxes']).tolist(),'angle':r['doc_preprocessor_res'].get('angle')}
    results.append(out)
    print('\n'.join(out['texts']),flush=True)
report={'seconds':time.monotonic()-started,'results':results}
(root/'artifacts/quality-fix/ocr-probe.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE',report['seconds'],flush=True)
