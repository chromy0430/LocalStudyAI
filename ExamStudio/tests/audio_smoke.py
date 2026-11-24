"""Opt-in speech/video test using a synthesized fixture, isolated storage."""
import sys,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import store,extract
from backend.api import new_source
store.DATA=store.APP/'artifacts/audio-data'
store.init()
source_id=store.uid()
path='uploads/'+source_id+'.mp4'
(store.DATA/path).write_bytes((store.APP/'artifacts/synthetic-with-audio.mp4').read_bytes())
new_source(source_id,'검증용 음성 포함 영상.mp4','video',path)
start=time.monotonic()
try:
    extract.ingest(source_id,'qwen3-vl:4b-instruct',True,lambda x:print(x,flush=True))
    rows=store.segments([source_id])
    assert any(r['locator']['mode']=='speech' for r in rows)
    assert any(r['locator']['mode']=='sampled_frame' for r in rows)
    result={'status':'passed','seconds':time.monotonic()-start,'segments':[
      {'text':r['text'],'locator':r['locator'],'embedded':bool(r['vector'])} for r in rows]}
except Exception as exc:
    result={'status':'failed','error':str(exc),'seconds':time.monotonic()-start}
print(json.dumps(result,ensure_ascii=False),flush=True)
(store.APP/'artifacts/audio-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
