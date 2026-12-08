"""Read-only search resources reused by the React frontend."""
from pathlib import PurePosixPath
from threading import RLock
import re
from .common import INDEX_DIR, STUDIO_DIR, allowed_kinds_for_groups, kind_group
from .storage import index_folders
from .search import load_combined, search_index, related_text, summarize_index, candidate_id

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
    row = {k: v for k, v in row.items() if k not in ('vector', 'embedding')}
    row['text'] = str(row.get('text', ''))[:9000]
    kind = row.get('kind', '')
    group = kind_group(kind)
    if group == 'video':
        row['start'] = float(row.get('start') or 0)
        row['end'] = float(row.get('end') or row['start'])
    row.update(source_id=str(i), filename=PurePosixPath(row.get('file', '')).name,
               title=PurePosixPath(row.get('file', '')).stem,
               code=row['text'], function='', project=PurePosixPath(row.get('file', '')).parent.name,
               kind_group=group)
    return row


def _keyword_hits(index, question, allowed, k, source):
    terms = [s.casefold() for s in re.findall(r'[\w가-힣]+', question) if len(s) > 1]
    if not terms:
        return []
    bucket_fn = getattr(index, 'keyword_buckets', None)
    if bucket_fn is not None:
        buckets = bucket_fn()
        ranked = []
        for kind in allowed:
            for i, file_path, stem_folded, hay in buckets.get(kind, ()):
                if source and file_path != source:
                    continue
                score = 0
                for term in terms:
                    if term in hay:
                        score += hay.count(term)
                if score:
                    if stem_folded and any(term in stem_folded for term in terms):
                        score += 3
                    ranked.append((score, i, index.records[i]))
        ranked.sort(key=lambda p: (-p[0], p[1]))
    else:
        ranked = []
        for i, row in enumerate(index.records):
            if row.get('kind') not in allowed or (source and row.get('file') != source):
                continue
            file_path = str(row.get('file', ''))
            stem = PurePosixPath(file_path).stem.casefold()
            text = (file_path + ' ' + str(row.get('text', ''))).casefold()
            score = sum(text.count(term) for term in terms)
            if stem and any(term in stem for term in terms):
                score += 3
            if score:
                ranked.append((score, i, row))
        ranked.sort(key=lambda p: (-p[0], p[1]))
    hits = []
    seen = set()
    for score, i, row in ranked:
        identity = candidate_id(row)
        if identity in seen:
            continue
        seen.add(identity)
        hits.append({**row, 'keyword_matches': score, 'origin': index.sources[i]})
        if len(hits) >= k:
            break
    return hits


def _semantic_hits(index, question, allowed, k, source):
    global _model
    import numpy as np
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer('google/embeddinggemma-2', device='cpu', local_files_only=True,
                                     config_kwargs={'vision_config': None, 'audio_config': None})
    vector = np.asarray(_model.encode(question, prompt_name='SearchQuery', normalize_embeddings=True), dtype=np.float32)
    return search_index(index, vector, allowed, k=k, source=source)


def _hybrid_hits(index, question, allowed, k, source):
    pool = max(k * 3, 24)
    sem_hits = _semantic_hits(index, question, allowed, pool, source)
    kw_hits = _keyword_hits(index, question, allowed, pool, source)
    combined = {}
    for rank, hit in enumerate(sem_hits, 1):
        key = candidate_id(hit)
        entry = combined.setdefault(key, {'row': dict(hit), 'rrf': 0.0})
        entry['rrf'] += 1.0 / (60 + rank)
    for rank, hit in enumerate(kw_hits, 1):
        key = candidate_id(hit)
        if key in combined:
            combined[key]['row']['keyword_matches'] = hit['keyword_matches']
            combined[key]['rrf'] += 0.9 / (60 + rank)
        else:
            combined[key] = {'row': dict(hit), 'rrf': 0.9 / (60 + rank)}
    ranked = sorted(combined.values(), key=lambda x: x['rrf'], reverse=True)
    return [{**item['row'], 'rrf_score': round(item['rrf'], 6)} for item in ranked[:k]]


def retrieve(payload):
    question = payload['question']
    query_text = payload.get('retrieval_query') or question
    groups = payload.get('types', ['pdf', 'video', 'code', 'document'])
    allowed = allowed_kinds_for_groups(groups)
    mode = payload.get('search_mode', 'hybrid')
    with LOCK:
        index = corpus()
        source = payload.get('source') or None
        if mode == 'keyword':
            hits = _keyword_hits(index, query_text, allowed, payload['count'], source)
        elif mode == 'semantic':
            hits = _semantic_hits(index, query_text, allowed, payload['count'], source)
        else:
            hits = _hybrid_hits(index, query_text, allowed, payload['count'], source)
        for hit in hits:
            hit['text'] = related_text(hit, index)
        if payload.get('review') and hits:
            from .evidence import review_evidence
            hits = review_evidence(question, hits, index.records)
        return [public_source(hit, i + 1) for i, hit in enumerate(hits)]


def catalog(query='', page=1):
    index = corpus()
    # Reuse pre-sorted file lists and precomputed summary from the loaded Index.
    q_folded = query.casefold()
    catalog_files = getattr(index, 'catalog_files', None)
    catalog_folded = getattr(index, 'catalog_files_folded', None)
    if catalog_files is not None and catalog_folded is not None:
        if q_folded:
            names = [name for name, folded in zip(catalog_files, catalog_folded) if q_folded in folded]
        else:
            names = catalog_files
    else:
        names = sorted({r['file'] for r in index.records if r.get('file')}, key=str.casefold)
        if q_folded:
            names = [n for n in names if q_folded in n.casefold()]
    pages = max(1, (len(names) + 29) // 30)
    page = min(pages, max(1, page))
    return {'files': names[(page - 1) * 30:page * 30], 'total': len(names),
            'page': page, 'pages': pages, 'stats': summarize_index(index)}
