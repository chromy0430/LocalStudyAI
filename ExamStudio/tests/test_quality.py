import json
from unittest.mock import patch
import pytest
from backend import store,extract,models,ocr
from backend.text_units import split_text
from backend.retrieval import rank
from backend.api import new_source


@pytest.fixture
def workspace(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path)
    store.init()
    return tmp_path


def test_question_units_preserve_all_text_without_mid_sentence_overlap():
    text='14. 다음 대화를 읽으세요.\n가: 방학에 뭐 할 거예요?\n나: 부산에 가려고 해요.\n\n15. 다음 문장의 뜻은 무엇입니까?'
    pieces=split_text(text,90)
    assert len(pieces)==2
    assert ''.join(''.join(x.split()) for x in pieces)==''.join(text.split())


def test_two_page_reading_order_and_uncertainty():
    lines=[]
    for i in range(8):
        lines.extend([{'text':f'왼쪽 문장 {i}','box':[30,30+i*50,850,60+i*50],'score':.98},
                      {'text':f'오른쪽 문장 {i}','box':[1100,30+i*50,1900,60+i*50],'score':.6 if i==3 else .98}])
    groups=ocr.columns(lines,2000,1400)
    assert [g[0] for g in groups]==['왼쪽','오른쪽']
    regions=[(name,group,0 if name=='왼쪽' else 960,1040 if name=='왼쪽' else 2000)
             for name,group in groups]
    rows=ocr.make_segments(regions,2000,1400,{'page':1},'preview.jpg',0)
    assert '오른쪽' not in rows[0]['text'] and '왼쪽' not in rows[-1]['text']
    assert rows[-1]['locator']['uncertain_lines']==['오른쪽 문장 3']


def test_photo_ocr_requires_review_before_indexing(workspace):
    path='uploads/photo.jpg';(workspace/path).write_bytes(b'fixture')
    source_id=store.uid();new_source(source_id,'photo.jpg','image',path)
    rows=[{'text':'사진에서 읽은 원문입니다. 부산에 가려고 해요.','locator':{'mode':'korean_ocr'},'image':''}]
    with patch.object(ocr,'transcribe',return_value=rows),patch.object(models,'embed') as embedding:
        extract.ingest(source_id,'',True,lambda _:None)
        embedding.assert_not_called()
    assert store.source(source_id)['status']=='review'
    with patch.object(models,'embed',return_value=([[1,0]],'version-v2')):
        extract.index_source(source_id,lambda _:None)
    assert store.source(source_id)['status']=='ready'
    assert store.segments([source_id])[0]['locator']['reviewed']


def test_reanalysis_archives_old_vectors_and_text(workspace):
    source_id=store.uid();new_source(source_id,'note','text')
    store.save_segments(source_id,[{'text':'old text','locator':{}}])
    with store.db() as con:con.execute('UPDATE segments SET vector=?,embedding_model=?',('[1,0]','old'))
    store.save_segments(source_id,[{'text':'new text','locator':{}}])
    with store.db() as con:snapshot=json.loads(con.execute('SELECT snapshot FROM source_revisions').fetchone()[0])
    assert snapshot[0]['text']=='old text' and snapshot[0]['vector']=='[1,0]'
    assert store.segments([source_id])[0]['text']=='new text'


def test_embedding_uses_document_and_query_instructions():
    calls=[]
    def fake(path,payload=None,timeout=300):
        if path=='/api/tags':return {'models':[{'name':models.EMBED_MODEL,'digest':'digest'}]}
        calls.append(payload);return {'embeddings':[[1,0]]}
    with patch.object(models,'call',side_effect=fake):
        _,identity=models.embed(['서울의 지하철'],titles=['한국어 교재'])
        models.embed(['교통수단'],purpose='query')
    assert calls[0]['input']==['title: 한국어 교재 | text: 서울의 지하철']
    assert calls[1]['input']==['task: search result | query: 교통수단']
    assert identity.endswith('|retrieval-v2')


def test_hybrid_search_keeps_rare_place_names():
    rows=[{'id':'wrong','text':'오늘 날씨와 여행 준비','score':.9},
          {'id':'right','text':'쿠알라룸푸르에서 페낭까지 4시간 걸려요.','score':.89}]
    assert rank(rows,'페낭까지 걸리는 시간')[0]['id']=='right'


def test_legacy_embeddings_are_not_offered_as_ready(workspace):
    sid=store.uid();new_source(sid,'legacy','text')
    store.save_segments(sid,[{'text':'legacy content','locator':{}}]);store.status(sid,'ready')
    with store.db() as con:con.execute('UPDATE segments SET vector=?,embedding_model=?',('[1,0]','old@digest'))
    public=store.list_all()['sources'][0]
    assert public['status']=='outdated'
    assert store.segments([sid])[0]['vector']=='[1,0]'


def test_native_pdf_formula_gets_original_preview_and_review(workspace):
    import pymupdf
    path=workspace/'formula.pdf'
    with pymupdf.open() as doc:
        page=doc.new_page();page.insert_text((50,50),'Solve the equation x + 2 = 5 and explain your answer in detail.')
        doc.save(path)
    rows=extract.pdf(path,'formula','',True,lambda _:None)
    assert rows[0]['locator']['mode']=='pdf_formula_review'
    assert 'x + 2 = 5' in rows[0]['text'] and store.asset(rows[0]['image']).exists()
