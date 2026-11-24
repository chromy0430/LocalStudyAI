import sys,json,time,re
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
from backend import store,ocr,models
out=root/'artifacts/quality-fix'
sid='af9a8499c32e4b7984ef72b496b4c352'
source=store.source(sid);start=time.monotonic()
rows=ocr.transcribe(store.asset(source['path']).read_bytes(),sid,{'page':1},lambda x:print(x,flush=True))
(out/'after-extraction.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
before=json.loads((out/'before-extraction.json').read_text(encoding='utf-8'))
normalize=lambda s:re.sub(r'\s+','',s)
old=normalize(' '.join(r['text'] for r in before));new=normalize(' '.join(r['text'] for r in rows))
phrases=['저는 서울의 지하철을 좋아합니다','제 고향은 페낭이에요','그 다리는 한국 회사가 만들었어요',
         '페낭까지 4시간 걸려요','캐나다의 대학교에서 같이 영어를 공부했습니다',
         '다음 주에 저는 남자 친구 부모님을 만날 겁니다','매운 음식을 못 먹어요','부산에 가려고 해요']
report={'source_id':sid,'seconds':time.monotonic()-start,'segments_before':len(before),'segments_after':len(rows),
        'known_phrase_checks':[{'phrase':p,'before':normalize(p) in old,'after':normalize(p) in new} for p in phrases]}
(out/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
