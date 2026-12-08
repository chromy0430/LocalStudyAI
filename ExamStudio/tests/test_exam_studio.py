import json
from pathlib import Path
from unittest.mock import patch
import pymupdf
import pytest
from starlette.testclient import TestClient
from backend import store, extract, exams, models, pdf, jobs
from backend.api import create_app, new_source


@pytest.fixture
def workspace(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'isolated-data')
    store.init()
    return store.DATA


def seed():
    source_id=store.uid()
    new_source(source_id,'학습 노트','text')
    store.save_segments(source_id,[{'text':'광합성은 빛에너지를 화학 에너지로 전환하는 과정이다. 식물은 이산화 탄소와 물을 사용한다.',
                                    'locator':{'page':1}}])
    return source_id,store.segments([source_id])[0]


def question(row):
    return {'kind':'multiple_choice','stem':'광합성에서 일어나는 에너지 전환으로 옳은 것은?',
            'passage':'식물의 광합성 과정을 조사하였다.', 'statements':['광합성에는 빛이 관여한다.','식물은 이산화 탄소를 사용한다.'],
            'choices':['빛에너지 → 화학 에너지','화학 에너지 → 빛에너지','전기 에너지 → 운동 에너지','열에너지 → 전기 에너지','운동 에너지 → 열에너지'],
            'answer':'1','explanation':'광합성은 빛에너지를 화학 에너지로 전환한다.',
            'source_id':row['id'],'quote':'광합성은 빛에너지를 화학 에너지로 전환하는 과정이다.'}


def sample_exam(row,count=5):
    checked=exams.validate_questions({'questions':[question(row)]},[row],1,'multiple_choice')[0]
    return {'id':store.uid(),'title':'과학탐구 영역','subject':'통합과학','paper':'A4',
            'questions':[{**checked,'stem':f'{i+1}번 탐구: '+checked['stem']} for i in range(count)]}


def test_new_store_never_reads_parent_index(workspace):
    assert store.list_all()=={'sources':[],'exams':[],'jobs':[]}
    source_id,row=seed()
    assert row['source_id']==source_id
    assert (workspace/'exam-studio.sqlite3').is_file()
    with pytest.raises(ValueError):store.asset('../outside.txt')


def test_embedding_commit_and_failure_preserve_extraction(workspace):
    source_id,row=seed()
    with patch.object(models,'embed',return_value=([[.3,.4]],'test@digest')):
        extract.index_source(source_id,lambda _:None)
    assert store.source(source_id)['status']=='ready'
    assert json.loads(store.segments([source_id])[0]['vector'])==[.3,.4]
    with patch.object(models,'embed',side_effect=RuntimeError('offline')):
        with pytest.raises(RuntimeError):extract.index_source(source_id,lambda _:None)
    assert store.segments([source_id])[0]['text']==row['text']


@pytest.mark.parametrize('url',['http://localhost:1','https://youtube.com.evil.test/watch?v=abcdefghijk',
    'https://youtube.com@127.0.0.1/watch?v=abcdefghijk','file:///tmp/test','https://youtube.com/playlist?list=test',
    'https://www.youtube.com:8443/watch?v=abcdefghijk'])
def test_youtube_only_accepts_video_hosts(url):
    with pytest.raises(ValueError):extract.youtube_id(url)


def test_youtube_normalizes_supported_links():
    assert extract.youtube_id('https://youtu.be/abcdefghijk?t=30')=='abcdefghijk'
    assert extract.youtube_id('https://www.youtube.com/watch?v=abcdefghijk')=='abcdefghijk'


def test_rejects_hallucinated_quote_source_duplicate_choices_and_answer(workspace):
    _,row=seed()
    for key,value in [('quote','존재하지 않는 인용 문장입니다.'),('source_id','not-a-source'),('answer','6'),('choices',['same']*5)]:
        q={**question(row),key:value}
        with pytest.raises(ValueError):exams.validate_questions({'questions':[q]},[row],1,'multiple_choice')
    assert len(exams.validate_questions({'questions':[question(row)]},[row],1,'multiple_choice'))==1


def test_retrieval_rejects_changed_embedding_model(workspace):
    source_id,row=seed()
    with store.db() as con:con.execute('UPDATE segments SET vector=?,embedding_model=?',('[1,0]','old@hash'))
    with patch.object(models,'embedding_identity',return_value='new@hash'):
        with pytest.raises(ValueError,match='모델'):exams.retrieve({'source_ids':[source_id],'topic':''})


def test_pdf_multipage_bounds_and_answers_separation(workspace):
    _,row=seed()
    exam=sample_exam(row,12)
    raw=pdf.render(exam)
    with pymupdf.open(stream=raw,filetype='pdf') as document:
        assert len(document)>=3
        text=''.join(page.get_text() for page in document)
        assert '12번 탐구' in text and '정답 및 해설' not in text
        assert '과학탐구 영역' in text
        for page in document:
            for block in page.get_text('blocks'):
                assert 0<=block[0]<block[2]<=page.rect.width+1
                assert 0<=block[1]<block[3]<=page.rect.height+1
    with pymupdf.open(stream=pdf.render(exam,True),filetype='pdf') as document:
        text=''.join(page.get_text() for page in document)
        assert '정답 및 해설' in text and '학습 노트' in text and '근거' in text


def test_pdf_text_extraction_retains_pages(workspace):
    path=workspace/'test.pdf'
    document=pymupdf.open()
    for i in range(2):
        page=document.new_page()
        page.insert_text((50,50),f'Page {i+1}: Photosynthesis transforms light into chemical energy. Plants use carbon dioxide and water.')
    document.save(path);document.close()
    rows=extract.pdf(path,'pdf-id','',False,lambda _:None)
    assert {r['locator']['page'] for r in rows}=={1,2}


def test_http_upload_note_edit_and_cross_origin(workspace):
    with TestClient(create_app()) as client:
        assert client.post('/api/sources',json={'title':'노트','text':'학습 내용입니다.'}).status_code==200
        assert len(client.get('/api/workspace').json()['sources'])==1
        assert client.post('/api/upload',headers={'X-Filename':'bad.exe'},content=b'abc').status_code==400
        result=client.post('/api/upload',headers={'X-Filename':'note.txt'},content=b'Valid note')
        assert result.status_code==200
        assert client.get('/api/workspace',headers={'Origin':'https://attacker.invalid'}).status_code==403
        source_id,row=seed()
        response=client.patch('/api/segments/'+row['id'],json={'text':'수정한 광합성 학습 내용입니다.'})
        assert response.status_code==200
        assert store.source(source_id)['status']=='edited'
        assert store.segments([source_id])[0]['vector'] is None


def test_restart_marks_incomplete_jobs(workspace):
    with store.db() as con:
        con.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?)',('job','import','target','running','working',store.now()))
    store.init()
    assert store.list_all()['jobs'][0]['state']=='error'


def test_oversized_note_and_empty_source_rejected(workspace):
    with TestClient(create_app()) as client:
        assert client.post('/api/sources',json={'title':'test','text':''}).status_code==400
        assert client.post('/api/sources',json={'title':'test','text':'a'*300001}).status_code==400
        assert client.post('/api/exams',json={'source_ids':[],'count':5}).status_code==400


def test_generated_choices_and_answer_leak_are_rejected(workspace):
    _,row=seed()
    q=question(row)
    with pytest.raises(ValueError):
        exams.validate_questions({'questions':[{**q,'choices':['1','2','3','4','5']}]},[row],1,'multiple_choice')
    with pytest.raises(ValueError):
        exams.validate_questions({'questions':[{**q,'passage':q['choices'][0]}]},[row],1,'multiple_choice')


def test_human_edit_preserves_evidence_and_updates_pdf(workspace):
    from backend.revision import revise
    _,row=seed();exam=sample_exam(row,1);store.save_exam(exam)
    corrected=revise(exam['id'],{'index':0,'stem':'수정된 질문: 광합성에서 에너지는 어떻게 전환되는가?',
                                'evidence':{'text':'forged'},'source_id':'forged'})
    assert corrected['questions'][0]['evidence']==exam['questions'][0]['evidence']
    assert corrected['questions'][0]['edited']
    with pymupdf.open(stream=pdf.render(corrected),filetype='pdf') as document:
        assert '수정된 질문' in ''.join(p.get_text() for p in document)


def test_long_passage_is_not_clipped(workspace):
    _,row=seed();exam=sample_exam(row,1)
    exam['questions'][0]['passage']='이것은 긴 지문이 여러 단과 페이지에 걸쳐 안전하게 이어지는지 확인하는 검사입니다. '*20
    with pymupdf.open(stream=pdf.render(exam),filetype='pdf') as document:
        text=''.join(p.get_text() for p in document)
        assert '빛에너지' in text


def test_audio_decoder_uses_mono_16khz(workspace):
    import wave,numpy as np
    from backend.video import audio_samples
    path=workspace/'audio.wav'
    with wave.open(str(path),'wb') as file:
        file.setnchannels(1);file.setsampwidth(2);file.setframerate(16000)
        file.writeframes((np.sin(np.arange(16000)*.1)*1000).astype('<i2').tobytes())
    values=audio_samples(path)
    assert values.shape==(16000,) and values.dtype==np.float32


def test_reversed_choice_pairs_are_duplicates_and_explanation_is_concise():
    assert exams.choice_key('산소와 포도당')==exams.choice_key('포도당과 산소')
    assert exams.concise_explanation('광합성은 에너지를 전환한다. 엽록체에서 일어난다. 이 문제는 생성되었다.')=='광합성은 에너지를 전환한다. 엽록체에서 일어난다.'


def test_curved_baseline_joins_upward_slanted_korean_line():
    from backend import ocr
    # Simulate curved right-page bottom line where right tail sits higher than left head.
    lines=[
        {'text':'19. 남자','score':.99,'box':[120,520,240,552],
         'poly':[[120,522],[240,510],[240,542],[120,554]]},
        {'text':'친구가 선물을 사 주었습니다. (O)','score':.95,'box':[255,478,760,536],
         'poly':[[255,508],[760,468],[760,500],[255,540]]},
    ]
    rows=ocr.reading_rows(lines)
    assert len(rows)==1
    assert rows[0]['text']=='19. 남자 친구가 선물을 사 주었습니다. (O)'


def test_margin_folio_filter_removes_outer_page_numbers():
    from backend import ocr
    body=[{'text':f'{i}. 본문 학습 문장입니다.','score':.95,'box':[120,100+i*45,780,132+i*45]} for i in range(1,10)]
    folios=[{'text':'148','score':.99,'box':[12,380,42,405]},
            {'text':'복습7','score':.92,'box':[965,420,992,460]}]
    kept=ocr.filter_margin_folios(body+folios,0,1000)
    texts=[x['text'] for x in kept]
    assert '148' not in texts and '복습7' not in texts
    assert len(kept)==len(body)


def test_vlm_refinement_accepts_character_fixes_and_rejects_hallucinations():
    from backend import ocr_refine
    assert ocr_refine.accept_refinement(
        '17.⑦에 들어갈 알맞은 말을 고르세요.',
        '17. ㉠에 들어갈 알맞은 말을 고르세요.',
    )=='17. ㉠에 들어갈 알맞은 말을 고르세요.'
    assert ocr_refine.accept_refinement(
        '서울에서 대전7가지 2시간 걸려요',
        '서울에서 대전까지 2시간 걸려요',
    )=='서울에서 대전까지 2시간 걸려요'
    # Reject changed question number or hallucinated long essay.
    assert ocr_refine.accept_refinement('17. 알맞은 말을 고르세요.','18. 알맞은 말을 고르세요.') is None
    assert ocr_refine.accept_refinement('13. 민수는 사과를 드렸어요.','완전히 다른 긴 설명 문장입니다. '*10) is None


def test_spread_gutter_detection_distinguishes_two_pages_from_wide_line():
    import numpy as np
    from backend import ocr
    spread=np.full((700,1200,3),240,dtype=np.uint8)
    for y in range(120,600,36):
        spread[y:y+8,100:520]=30
        spread[y:y+8,680:1100]=30
    cut=ocr.find_spread_gutter(spread)
    assert cut is not None and 520<=cut<=680

    continuous=np.full((700,1200,3),240,dtype=np.uint8)
    for y in range(120,600,36):
        continuous[y:y+8,100:1100]=30
    assert ocr.find_spread_gutter(continuous) is None

