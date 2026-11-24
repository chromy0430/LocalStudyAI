"""Literal, optional publication credits shared by web and MCP tools."""
from pathlib import Path
import json
import shutil
import uuid
from . import ebooks

FIELDS={'title':100,'subtitle':160,'author':100,'editor':100,'publisher':100}


def normalize(values):
    result={}
    if not isinstance(values,dict) or set(values)-set(FIELDS):
        raise ValueError('수정할 전자책 표기 항목을 확인하세요.')
    for key,value in values.items():
        if not isinstance(value,str) or len(value)>FIELDS[key] or '\n' in value or '\r' in value:
            raise ValueError('표지 표기는 줄바꿈 없이 허용 길이 안에서 입력하세요.')
        result[key]=value.strip()
    if 'title' in result and not result['title']:raise ValueError('제목을 입력하세요.')
    return result


def snapshot(directory):
    revision=uuid.uuid4().hex
    target=directory/'revisions'
    target.mkdir(exist_ok=True)
    shutil.copy2(directory/'book.json',target/f'metadata-{revision}.json')
    final=directory/'final'/f'{directory.name}.pdf'
    if final.is_file():shutil.copy2(final,target/f'publication-{revision}.pdf')
    return revision


def update(book_id,values):
    clean=normalize(values)
    with ebooks.LOCK:
        directory=ebooks.book_path(book_id)
        book=json.loads((directory/'book.json').read_text(encoding='utf-8'))
        if any(book.get(k,'')!=v for k,v in clean.items()):
            revision=snapshot(directory)
            book.update(clean,publication_stale=True,metadata_revision=revision)
            ebooks.dump(directory/'book.json',book)
        return ebooks.read(book_id)


def ready_pdf(book_id):
    directory=ebooks.book_path(book_id)
    book=json.loads((directory/'book.json').read_text(encoding='utf-8'))
    final=directory/'final'/f'{book_id}.pdf'
    report=directory/'gate-report.json'
    if book.get('publication_stale') or not final.is_file() or not report.is_file():return None
    return final if json.loads(report.read_text(encoding='utf-8')).get('pass') else None
