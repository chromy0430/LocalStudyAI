import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest
import pymupdf

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_core import ebook_sources as sources
from studio_core import ebooks


@pytest.fixture
def corpus(tmp_path,monkeypatch):
    monkeypatch.setattr(sources,'ROOT',tmp_path)
    monkeypatch.setattr(ebooks,'ROOT',tmp_path)
    monkeypatch.setattr(ebooks,'BOOKS',tmp_path/'planning'/'ebooks')
    (tmp_path/'pdfs').mkdir()
    path=tmp_path/'pdfs'/'shader.pdf'
    doc=pymupdf.open()
    doc.new_page().insert_text((30,40),'Shader Graph source page one. Use shared GPU buffers.')
    doc.new_page().insert_text((30,40),'Unindexed private page. Must not enter the book.')
    doc.save(path)
    rows=[{'file':'pdfs/shader.pdf','page':1,'kind':'pdf_text','text':'Shader Graph source page one.'}]
    monkeypatch.setattr(ebooks,'status',lambda:{'available':True})
    monkeypatch.setattr(ebooks,'worker',lambda operation,payload: sources.collect_sources(payload['selections'],rows))
    return tmp_path,path,rows


def chapter(body='# Shader\n\nA sourced explanation with enough detail to be useful. [S1, PDF 1쪽]\n'+'A'*100):
    return {'title':'Shader','summary':'Explain the source and how to inspect its inputs.','body':body,'source_ids':['S1']}


def test_index_membership_and_page_boundary(corpus):
    root,path,rows=corpus
    before=path.read_bytes()
    evidence=sources.collect_sources([{'file':'pdfs/shader.pdf','pages':[1]}],rows)
    assert evidence['sources'][0]['pages']==[1]
    assert 'Unindexed private page' not in str(evidence)
    assert path.read_bytes()==before
    with pytest.raises(ValueError,match='확인되지 않은'):
        sources.collect_sources([{'file':'pdfs/shader.pdf','pages':[2]}],rows)
    with pytest.raises(ValueError):
        sources.collect_sources([{'file':'pdfs/shader.pdf','pages':[True]}],rows)
    with pytest.raises(ValueError):
        sources.source_path('../credentials.json')
    (root/'index').mkdir()
    (root/'index'/'records.json').write_text('secret')
    with pytest.raises(ValueError):
        sources.source_path('index/records.json')


def test_search_pagination_does_not_open_models(corpus):
    root,path,rows=corpus
    result=sources.find_sources('셰이더',1,0,rows)
    assert result['sources'][0]['file']=='pdfs/shader.pdf'
    assert result['index_policy']=='read_only'
    assert sources.find_sources('shader',1,1,rows)['sources']==[]
    with pytest.raises(ValueError):
        sources.find_sources(' '*5,1,0,rows)


def test_citations_revisions_and_rejected_save_is_atomic(corpus):
    root,path,rows=corpus
    book=ebooks.create('Shader book','shader',[{'file':'pdfs/shader.pdf','pages':[1]}])
    book_id=book['book_id']
    first=ebooks.save(book_id,[chapter()])
    before=ebooks.read(book_id)
    revision=ebooks.book_path(book_id)/'revisions'/(first['revision']+'.json')
    saved=revision.read_bytes()
    bad=chapter(); bad['source_ids']=['S99']
    with pytest.raises(ValueError):
        ebooks.save(book_id,[chapter(),bad])
    assert ebooks.read(book_id)==before
    assert revision.read_bytes()==saved
    with pytest.raises(ValueError):
        ebooks.save(book_id,[chapter('# Shader\n\n'+('image '*30)+'![leak](../../index/vectors.npy) [S1]')])
    with pytest.raises(ValueError):
        ebooks.book_path('../index')
    second=ebooks.save(book_id,[chapter()])
    assert second['revision']!=first['revision']
    assert revision.read_bytes()==saved


def test_quality_failure_never_returns_final_pdf(corpus,monkeypatch):
    root,path,rows=corpus
    book=ebooks.create('Shader book','shader',[{'file':'pdfs/shader.pdf','pages':[1]}])
    ebooks.save(book['book_id'],[chapter()])
    calls=[]
    def run(args,**kwargs):
        assert kwargs['stdin']==ebooks.subprocess.DEVNULL
        calls.append(args)
        return Mock(returncode=0 if len(calls)==1 else 1,stdout='quality fail',stderr='G7')
    monkeypatch.setattr(ebooks.subprocess,'run',run)
    result=ebooks.export(book['book_id'])
    assert result['quality_pass'] is False
    assert result['failed_step']=='qc_gate.py'
    assert 'pdf' not in result
    assert len(calls)==2


def test_missing_engine_is_optional(corpus,monkeypatch):
    monkeypatch.setattr(ebooks,'status',lambda:{'available':False})
    with pytest.raises(RuntimeError,match='설치'):
        ebooks.create('Book','shader',[{'file':'pdfs/shader.pdf','pages':[1]}])


def test_changed_source_stops_before_build(corpus,monkeypatch):
    root,path,rows=corpus
    book=ebooks.create('Shader book','shader',[{'file':'pdfs/shader.pdf','pages':[1]}])
    ebooks.save(book['book_id'],[chapter()])
    path.write_bytes(b'changed PDF')
    run=Mock(side_effect=AssertionError('build must not run'))
    monkeypatch.setattr(ebooks.subprocess,'run',run)
    with pytest.raises(ValueError,match='変更|변경'):
        ebooks.export(book['book_id'])
    run.assert_not_called()
