"""Read-only search resources reused by the Astryx frontend."""
from functools import lru_cache
from threading import RLock
import re
from .common import INDEX_DIR, STUDIO_DIR, KINDS
from .storage import index_folders
from .search import load_combined, search_index, related_text, summarize_index

LOCK = RLock()
_token = None
_index = None
_model = None


def corpus():
    global _token, _index
    token = tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns)
                  for folder in index_folders(INDEX_DIR, STUDIO_DIR)
                  for p in (folder/'vectors.npy', folder/'records.json') if p.is_file())
    with LOCK:
        if _index is None or _token != token:
            _index = load_combined()
            _token = token
        return _index


def public_source(row, i=0):
    from pathlib import PurePosixPath
    row = {k:v for k,v in row.items() if k not in ('vector', 'embedding')}
    row['text'] = str(row.get('text', ''))[:9000]
    row.update(source_id=str(i), filename=PurePosixPath(row.get('file','')).name,
               title=PurePosixPath(row.get('file','')).stem,
               code=row['text'], function='', project=PurePosixPath(row.get('file','')).parent.name)
    row['kind_group'] = ('pdf' if row.get('kind','').startswith('pdf_') else
                         'video' if row.get('kind') in ('video','audio','transcript') else
                         'code' if row.get('kind')=='source_code' else 'document')
    return row


def retrieve(payload):
    global _model
    import numpy as np
    question = payload['question']
    groups = payload.get('types', ['pdf','video','code','document'])
    allowed = {kind for kind in KINDS if
               ('pdf' if kind.startswith('pdf_') else 'video' if kind in ('video','audio','transcript')
                else 'code' if kind=='source_code' else 'document') in groups}
    with LOCK:
        index = corpus()
        source = payload.get('source') or None
        if payload.get('search_mode') == 'keyword':
            terms = [s.casefold() for s in re.findall(r'[\w가-힣]+',question) if len(s)>1]
            ranked = []
            for row in index.records:
                if row.get('kind') not in allowed or (source and row.get('file')!=source): continue
                text = (row.get('file','')+' '+str(row.get('text',''))).casefold()
                score = sum(text.count(term) for term in terms)
                if score: ranked.append((score,row))
            ranked.sort(key=lambda p:p[0],reverse=True)
            hits = []
            seen = set()
            for score,row in ranked:
                identity = (row.get('file'),row.get('page'),row.get('chunk_index'),row.get('start'))
                if identity in seen: continue
                seen.add(identity); hits.append({**row,'keyword_matches':score})
                if len(hits)>=payload['count']: break
        else:
            if _model is None:
                from sentence_transformers import SentenceTransformer
                _model = SentenceTransformer('google/embeddinggemma-2',device='cpu',local_files_only=True,
                         config_kwargs={'vision_config':None,'audio_config':None})
            vector = np.asarray(_model.encode(question,prompt_name='SearchQuery',normalize_embeddings=True),dtype=np.float32)
            hits = search_index(index,vector,allowed,k=payload['count'],source=source)
        for hit in hits: hit['text'] = related_text(hit,index.records)
        if payload.get('review') and hits:
            from .evidence import review_evidence
            hits = review_evidence(question,hits,index.records)
        return [public_source(hit,i+1) for i,hit in enumerate(hits)]


def catalog(query='', page=1):
    index = corpus()
    # The catalog shares the cached corpus, without reading source files or vectors again.
    names = sorted({r['file'] for r in index.records if r.get('file')},key=str.casefold)
    names = [n for n in names if query.casefold() in n.casefold()]
    pages = max(1,(len(names)+29)//30)
    page = min(pages,max(1,page))
    return {'files':names[(page-1)*30:page*30], 'total':len(names),
            'page':page,'pages':pages,'stats':summarize_index(index)}
