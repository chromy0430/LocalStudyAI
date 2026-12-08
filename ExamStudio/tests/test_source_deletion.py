import pytest
from starlette.testclient import TestClient
from backend import store, jobs
from backend.api import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, 'DATA', tmp_path / 'library')
    with TestClient(create_app()) as app:
        yield app


def add(client, title):
    return client.post('/api/sources', json={'title': title, 'text': '학습 노트'}).json()['source_id']


def bulk(client, ids):
    return client.request('DELETE', '/api/sources', json={'source_ids':ids})


def test_single_and_all_preserve_other_ocr_exams_and_models(client):
    a, b = add(client, 'A'), add(client, 'B')
    for key in (a,b):
        image='previews/'+key+'-ocr-test.jpg'
        (store.DATA/image).write_bytes(b'preview')
        for text in ('before','corrected'):
            store.save_segments(key,[{'text':text,'locator':{'page':1},'image':image}])
    (store.DATA/'previews'/f'{a}.jpg').write_bytes(b'old')
    (store.DATA/'models'/'keep').write_bytes(b'model')
    store.save_exam({'id':'saved','title':'saved','questions':[{'evidence':{'quote':'before'}}]})
    with store.db() as con:
        con.execute("UPDATE segments SET vector='[0.1]',embedding_model='fixture'")
        con.execute("INSERT INTO jobs VALUES ('old','import',?,'done','ok','')",(a,))
    preserved=store.segments([b])
    assert client.delete('/api/sources/'+a).json()=={'deleted':1,'cleanup_pending':0}
    assert store.segments([a])==[] and store.segments([b])==preserved
    assert not list((store.DATA/'previews').glob(a+'*'))
    assert not (store.DATA/'uploads'/f'{a}.txt').exists()
    assert (store.DATA/'previews'/f'{b}-ocr-test.jpg').is_file()
    assert client.get('/api/sources/'+a+'/original').status_code==404
    assert client.delete('/api/sources/'+a).status_code==404
    with store.db() as con:
        assert con.execute('SELECT source_id FROM source_revisions').fetchall()[0][0]==b
        assert not con.execute('SELECT 1 FROM jobs WHERE target=?',(a,)).fetchone()
    assert bulk(client,[b]).json()['deleted']==1
    assert bulk(client,[]).json()['deleted']==0
    assert store.list_all()['sources']==[]
    assert store.read_exam('saved')['questions'][0]['evidence']['quote']=='before'
    assert (store.DATA/'models'/'keep').read_bytes()==b'model'


def test_stale_confirmation_and_busy_jobs_are_atomic(client):
    a, b = add(client,'a'), add(client,'b')
    assert bulk(client,[a]).status_code==409
    with store.db() as con:
        con.execute("INSERT INTO jobs VALUES ('busy','exam','exam-id','running','','')")
        con.execute("INSERT INTO exam_job_sources VALUES ('busy',?)",(a,))
    assert bulk(client,[a,b]).status_code==409
    assert client.delete('/api/sources/'+a).status_code==409
    assert client.delete('/api/sources/'+b).status_code==200
    with pytest.raises(ValueError):jobs.start('import',b,lambda report: None)
    with store.db() as con:
        con.execute("UPDATE jobs SET state='done'")
        con.execute("INSERT INTO jobs VALUES ('ocr','import',?,'queued','','')",(a,))
    assert client.delete('/api/sources/'+a).status_code==409
    assert client.delete('/api/sources/'+a,headers={'Origin':'https://example.org'}).status_code==403
    assert client.delete('/api/sources').status_code==400
    assert store.source(a)


def test_locked_upload_cleanup_retries_on_restart(client, monkeypatch):
    from pathlib import Path
    key=add(client,'locked')
    file=store.DATA/'uploads'/f'{key}.txt'
    original=Path.unlink
    def locked(path, **kwargs):
        if path==file:raise PermissionError('locked')
        return original(path,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'unlink',locked)
        assert client.delete('/api/sources/'+key).json()=={'deleted':1,'cleanup_pending':1}
    assert file.exists()
    store.init()
    assert not file.exists()


def test_bulk_removes_legacy_uploads_and_keeps_shared_preview(client):
    from backend.api import new_source
    a,b=store.uid(),store.uid()
    legacy=store.DATA/'uploads'/'original-note.txt'
    legacy.write_text('example')
    shared=store.DATA/'previews'/'shared.jpg'
    shared.write_bytes(b'image')
    new_source(a,'legacy','text','uploads/original-note.txt')
    new_source(b,'shared','image')
    for key in [a,b]:
        store.save_segments(key,[{'text':'old','locator':{},'image':'previews/shared.jpg'}])
    assert client.delete('/api/sources/'+a).status_code==200
    assert not legacy.exists() and shared.exists()
    c=add(client,'new')
    assert bulk(client,[b,c]).json()['deleted']==2
    assert not shared.exists()
