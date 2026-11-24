"""Read-only ebook evidence selection from the current merged embedding index."""
from collections import Counter
import hashlib
from pathlib import Path
import re

from .common import ROOT


def source_path(relative):
    relative = str(relative).replace('\\', '/')
    path = (ROOT / relative).resolve()
    if (not path.is_relative_to(ROOT) or path == ROOT
            or path.relative_to(ROOT).parts[0] not in {'pdfs', 'videos', 'code', 'documents'}
            or not path.is_file()):
        raise ValueError('임베딩 자료 폴더 안의 실제 파일만 사용할 수 있습니다.')
    return path


def load_records():
    from .search import load_combined
    return load_combined().records


def find_sources(keyword, limit=10, offset=0, records=None):
    if not isinstance(keyword, str) or not 1 <= len(keyword.strip()) <= 200:
        raise ValueError('검색어는 1~200자로 지정하세요.')
    if not 1 <= limit <= 30 or not 0 <= offset <= 10000:
        raise ValueError('자료 수는 1~30, 시작 위치는 0~10000으로 지정하세요.')
    terms = keyword.casefold().split()
    if any(term in {'셰이더', '쉐이더'} for term in terms):
        terms += ['shader', 'hlsl']
    sources = {}
    for row in records if records is not None else load_records():
        name = str(row.get('file', '')).replace('\\', '/')
        text = str(row.get('text') or '')
        score = sum(text.casefold().count(term) for term in set(terms))
        if not score and not any(term in name.casefold() for term in terms):
            continue
        try:
            source_path(name)
        except ValueError:
            continue
        item = sources.setdefault(name, {'file':name, 'matched_records':0, 'score':0,
                                         'pages':set(), 'kinds':Counter(), 'preview':text[:500]})
        item['matched_records'] += 1
        item['score'] += max(score, 1)
        item['kinds'][row.get('kind', '')] += 1
        if type(row.get('page')) is int:
            item['pages'].add(row['page'])
    ordered = sorted(sources.values(), key=lambda r:(-r['score'], r['file']))
    result = []
    for item in ordered[offset:offset+limit]:
        result.append({**item, 'pages':sorted(item['pages']), 'kinds':dict(item['kinds'])})
    return {'mode':'lexical_existing_index', 'terms':sorted(set(terms)), 'total_files':len(ordered),
            'offset':offset, 'next_offset':offset+limit if offset+limit < len(ordered) else None,
            'sources':result, 'index_policy':'read_only'}


def collect_sources(selections, records=None, keyword=''):
    """Require indexed file/page membership; read PDFs without rewriting them."""
    if not isinstance(selections, list) or not 1 <= len(selections) <= 12:
        raise ValueError('원문 파일은 1~12개를 선택하세요.')
    records = records if records is not None else load_records()
    selected = []
    seen = set()
    total_pages = 0
    total_chars = 0
    for selection in selections:
        path = source_path(selection['file'])
        name = path.relative_to(ROOT).as_posix()
        if name in seen:
            raise ValueError('같은 파일의 쪽수는 하나의 선택 항목에 모으세요.')
        seen.add(name)
        rows = [r for r in records if str(r.get('file','')).replace('\\','/') == name]
        if not rows:
            raise ValueError(f'현재 임베딩 인덱스에 없는 파일: {name}')
        pages = selection.get('pages', [])
        evidence = []
        if path.suffix.casefold() == '.pdf':
            if not isinstance(pages, list) or not pages or any(type(p) is not int or p < 1 for p in pages):
                raise ValueError('PDF는 1부터 시작하는 쪽수 목록을 지정하세요.')
            pages = sorted(set(pages))
            total_pages += len(pages)
            if total_pages > 120:
                raise ValueError('한 책의 원문 선택은 최대 120쪽입니다.')
            available = {r.get('page') for r in rows if str(r.get('kind','')).startswith('pdf_')}
            if not set(pages).issubset(available):
                raise ValueError(f'임베딩에서 확인되지 않은 PDF 쪽수: {sorted(set(pages)-available)}')
            import pymupdf
            with pymupdf.open(path) as document:
                for page in pages:
                    if page > len(document):
                        raise ValueError('원본 PDF 쪽수가 인덱스와 다릅니다.')
                    text = document[page-1].get_text().strip()
                    if len(text) < 20 or text.count('\ufffd') > len(text)*0.02:
                        raise ValueError(f'{name} {page}쪽: 원문 텍스트 확인/OCR이 필요합니다.')
                    evidence.append({'page':page, 'text':text})
            rows = [r for r in rows if r.get('page') in pages]
        else:
            if pages:
                raise ValueError('PDF 이외의 자료에는 pages를 지정하지 마세요.')
            if keyword:
                terms=keyword.casefold().split()
                if any(term in {'셰이더','쉐이더'} for term in terms):terms+=['shader','hlsl']
                matches={i for i,row in enumerate(rows) if any(term in str(row.get('text') or '').casefold() for term in terms)}
                if matches:
                    # Include adjacent indexed chunks for definitions and call-site context.
                    keep={j for i in matches for j in (i-1,i,i+1) if 0<=j<len(rows)}
                    rows=[row for i,row in enumerate(rows) if i in keep]
            for row in rows[:100]:
                text = str(row.get('text') or '').strip()
                if text:
                    evidence.append({k:row.get(k) for k in ['kind','line_start','line_end','start','end','text']})
            if not evidence:
                raise ValueError('선택한 파일에 읽을 수 있는 임베딩 본문이 없습니다.')
        total_chars += sum(len(e['text']) for e in evidence)
        if total_chars > 500000:
            raise ValueError('출처 본문이 너무 큽니다. 파일이나 쪽수를 나누어 선택하세요.')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024), b''):
                digest.update(block)
        selected.append({'source_id':f'S{len(selected)+1}', 'file':name, 'sha256':digest.hexdigest(),
                         'pages':pages, 'indexed_records':[{k:r.get(k) for k in
                          ['kind','page','chunk_index','line_start','line_end','start','end']} for r in rows],
                         'evidence':evidence, 'extraction':'local_pdf_text' if pages else 'indexed_excerpt'})
    return {'policy':'existing_embedded_sources_only', 'page_numbering':'physical PDF page, 1-based',
            'sources':selected}
