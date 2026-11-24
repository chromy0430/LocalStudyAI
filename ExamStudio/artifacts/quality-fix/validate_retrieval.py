import sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
from backend import store,extract,exams
from backend.api import new_source
from run import ensure_local_models
ensure_local_models()
rows=json.loads((root/'artifacts/quality-fix/after-extraction.json').read_text(encoding='utf-8'))
store.DATA=root/'artifacts/quality-fix/retrieval-validation-data';store.init()
sid=store.uid();new_source(sid,'한국어 교재 OCR 검증','image')
store.save_segments(sid,[{**r,'image':''} for r in rows]);extract.index_source(sid,print)
checks=[]
for query,expected in [('쿠알라룸푸르에서 페낭까지 걸리는 시간','4시간'),('한국 회사가 만든 것은','다리'),
                        ('방학에 부산에 가려고 하는 대화','부산'),('남자 친구와 처음 만난 나라','캐나다')]:
    hits=exams.retrieve({'source_ids':[sid],'topic':query})
    found=any(expected in hit['text'] for hit in hits[:3])
    checks.append({'query':query,'expected':expected,'found_top3':found,'top3':[hit['text'][:250] for hit in hits[:3]]})
    print(query,found,flush=True)
(root/'artifacts/quality-fix/retrieval-validation.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
if not all(c['found_top3'] for c in checks):raise SystemExit(1)
