from __future__ import annotations
import gzip
import json
import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import numpy as np
from .common import INDEX_DIR, STUDIO_DIR, ROOT, KINDS, kind_group, read_json, within_root
from .storage import index_folders

@dataclass
class Index:
    vectors: np.ndarray
    records: list[dict]
    sources: list[str]
    text_lookup: dict | None = None
    catalog_files: list[str] | None = None
    catalog_files_folded: list[str] | None = None
    catalog_summary: dict | None = None
    video_files: frozenset[str] | None = None
    preview_lookup: dict | None = None
    _kw_by_kind: dict | None = None

    def keyword_buckets(self) -> dict[str, list[tuple[int, str, str, str]]]:
        """Lazily group pre-lowercased haystacks and cached filename stems by record kind."""
        if self._kw_by_kind is not None:
            return self._kw_by_kind
        buckets: dict[str, list[tuple[int, str, str, str]]] = {}
        stem_cache: dict[str, str] = {}
        for i, row in enumerate(self.records):
            file_path = str(row.get('file', ''))
            stem_folded = stem_cache.get(file_path)
            if stem_folded is None:
                stem_folded = PurePosixPath(file_path).stem.casefold()
                stem_cache[file_path] = stem_folded
            hay = f"{file_path} {str(row.get('text', ''))}".casefold()
            buckets.setdefault(row.get('kind', ''), []).append((i, file_path, stem_folded, hay))
        self._kw_by_kind = buckets
        return buckets


def candidate_id(record: dict):
    if record.get('kind','').startswith('pdf_'):
        return (record.get('file'),record.get('page'))
    if record.get('kind') in ('text_document','source_code'):
        return (record.get('file'),record.get('chunk_index'),record.get('line_start'),record.get('line_end'))
    return (record.get('file'),record.get('start'),record.get('end'))


def _load_one(folder: Path):
    vec_file = folder / 'vectors.npy'
    rec_json = folder / 'records.json'
    rec_gz = folder / 'records.json.gz'
    rec_file = rec_json if rec_json.is_file() else (rec_gz if rec_gz.is_file() else None)
    if not vec_file.is_file() and rec_file is None:
        return None
    if not vec_file.is_file() or rec_file is None:
        raise ValueError(f'{folder}: 벡터와 메타데이터 파일 중 하나가 없습니다. 기존 파일을 보존하고 중단합니다.')
    if rec_file.suffix == '.gz':
        with gzip.open(rec_file, 'rt', encoding='utf-8') as stream:
            records = json.load(stream)
    else:
        records = json.loads(rec_file.read_text(encoding='utf-8'))
    # mmap supports float32 and float16 compact vectors without copying the full matrix.
    vectors = np.load(vec_file, mmap_mode='r', allow_pickle=False)
    if vectors.ndim != 2 or vectors.shape[0] != len(records):
        raise ValueError(f'{folder}: 임베딩과 메타데이터의 개수가 맞지 않습니다')
    return vectors, records


class VectorBlocks:
    """Read-only mmap blocks; filtering/merging never copies the full matrix."""
    def __init__(self, blocks):
        self.blocks = blocks
        dimensions = {vec.shape[1] for vec, keep in blocks}
        if len(dimensions) != 1:
            raise ValueError('기존 인덱스와 Studio 임베딩의 벡터 차원이 다릅니다')
        self.shape = (sum(len(keep) for _, keep in blocks), dimensions.pop())
        self._inv_norms = []
        self._is_full = []
        for vectors, keep in blocks:
            n = len(vectors)
            is_full = (
                len(keep) == n
                and (n <= 1 or (int(keep[0]) == 0 and int(keep[-1]) == n - 1 and bool(np.all(keep[1:] > keep[:-1]))))
            )
            self._is_full.append(is_full)
            inv = np.empty(n, dtype=np.float32)
            for start in range(0, n, 8192):
                block = np.asarray(vectors[start:start+8192], dtype=np.float32)
                norms = np.sqrt(np.einsum('ij,ij->i', block, block))
                inv[start:start+len(block)] = 1.0 / np.maximum(norms, 1e-8)
            self._inv_norms.append(inv)

    def __matmul__(self, query):
        results = []
        for (vectors, keep), inv, is_full in zip(self.blocks, self._inv_norms, self._is_full):
            scores = np.empty(len(vectors), dtype=np.float32)
            for start in range(0, len(vectors), 8192):
                block = np.asarray(vectors[start:start+8192], dtype=np.float32)
                scores[start:start+len(block)] = (block @ query) * inv[start:start+len(block)]
            results.append(scores if is_full else scores[keep])
        return results[0] if len(results) == 1 else np.concatenate(results)


def _build_index_caches(records: list[dict]) -> dict:
    """Populate lookup tables, catalog lists, and summary counts in a single pass."""
    text_lookup = {}
    docs, pdf, vid, sources = set(), set(), set(), set()
    preview_lookup = {}
    for r in records:
        kind = r.get('kind', '')
        rel = r.get('file')
        if kind in ('pdf_text', 'transcript') and r.get('text'):
            key = candidate_id(r)
            bucket = text_lookup.setdefault(key, [])
            if len(bucket) < 3:
                bucket.append(str(r['text']))
        if rel:
            docs.add(rel)
            group = kind_group(kind)
            if group == 'pdf':
                pdf.add(rel)
            elif group == 'video':
                vid.add(rel)
            else:
                sources.add(rel)
            if kind.startswith('pdf_') or r.get('page') is not None:
                preview_lookup.setdefault((rel, str(r.get('page', ''))), r)
    catalog_files = sorted(docs, key=str.casefold)
    return {
        'text_lookup': text_lookup,
        'catalog_files': catalog_files,
        'catalog_files_folded': [name.casefold() for name in catalog_files],
        'catalog_summary': {
            'items': len(records),
            'files': len(docs),
            'pdf': len(pdf),
            'video': len(vid),
            'text_code': len(sources),
        },
        'video_files': frozenset(vid),
        'preview_lookup': preview_lookup,
    }


def load_combined() -> Index:
    portable_env = os.environ.get('LOCALSTUDY_PORTABLE_DIR', '').strip()
    if portable_env:
        item = _load_one(Path(portable_env))
        if item is None:
            raise FileNotFoundError(f'경량 검색 번들이 없습니다: {portable_env}')
        vectors, rows = item
        keep = np.arange(len(rows), dtype=np.int64)
        return Index(
            vectors=VectorBlocks([(vectors, keep)]),
            records=rows,
            sources=['portable'] * len(rows),
            **_build_index_caches(rows),
        )
    layers=[]
    for folder in index_folders(INDEX_DIR, STUDIO_DIR):
        item=_load_one(folder)
        if item is not None:
            layers.append(('legacy' if folder==INDEX_DIR else 'studio',item))
    if not layers:
        raise FileNotFoundError('저장된 검색 인덱스가 없습니다')
    # Work backwards so the latest complete file update shadows all older chunks.
    newer_files=set(); chosen=[]; exists_cache={}
    root=os.path.normcase(os.path.abspath(ROOT))
    for origin,(vectors,rows) in reversed(layers):
        keep=[]; layer_files=set()
        for i,row in enumerate(rows):
            rel=str(row.get('file','')).replace('\\','/')
            if not rel:
                continue
            identity=os.path.normcase(rel)
            layer_files.add(identity)
            if identity in newer_files:
                continue
            if identity not in exists_cache:
                path=os.path.normcase(os.path.abspath(os.path.join(root,rel)))
                try:
                    exists_cache[identity]=(os.path.commonpath([root,path])==root and os.path.isfile(path))
                except (ValueError,OSError):
                    exists_cache[identity]=False
            if exists_cache[identity]: keep.append(i)
        newer_files.update(layer_files)
        if keep: chosen.append((origin,vectors,rows,np.asarray(keep,dtype=np.int64)))
    records=[]; sources=[]; blocks=[]
    for origin,vectors,rows,keep in reversed(chosen):
        blocks.append((vectors,keep))
        records.extend(rows[i] for i in keep)
        sources.extend([origin]*len(keep))
    if not blocks:
        raise ValueError('인덱스는 있지만 원본 파일을 찾을 수 없습니다')
    return Index(vectors=VectorBlocks(blocks), records=records, sources=sources, **_build_index_caches(records))


def search_index(index:Index,query_vec,allowed_kinds,k=6,source=None):
    q=np.array(query_vec,dtype=np.float32,copy=True).reshape(-1)
    if q.size!=index.vectors.shape[1]:
        raise ValueError(f'질문 벡터 차원 {q.size}, 검색 데이터 {index.vectors.shape[1]}')
    q/=max(np.linalg.norm(q),1e-8)
    scores = index.vectors @ q
    n = len(scores)
    if n == 0 or k <= 0:
        return []
    # Top-k partial selection instead of sorting every embedding on every query.
    take = min(n,max(k*8,64))
    while True:
        if take == n:
            ranked = np.argsort(-scores)
        else:
            best = np.argpartition(scores, n-take)[-take:]
            ranked = best[np.argsort(-scores[best])]
        hits=[];seen=set()
        for idx in ranked:
            rec=index.records[int(idx)]
            if rec.get('kind') not in allowed_kinds:continue
            if source and rec.get('file')!=source:continue
            key=candidate_id(rec)
            if key in seen:continue
            seen.add(key)
            hits.append({**rec,'score':float(scores[idx]),'origin':index.sources[int(idx)]})
            if len(hits)>=k:
                return hits
        if take == n:
            return hits
        take = min(n,take*2)


def related_text(record, all_records):
    if record.get('text'):
        return str(record['text'])
    key = candidate_id(record)
    lookup = getattr(all_records, 'text_lookup', None)
    if isinstance(all_records, dict):
        lookup = all_records
    if lookup is not None:
        return '\n\n'.join(lookup.get(key, ()))
    blocks = []
    for r in all_records:
        if candidate_id(r) == key and r.get('kind') in ('pdf_text', 'transcript') and r.get('text'):
            blocks.append(str(r['text']))
            if len(blocks) >= 3:
                break
    return '\n\n'.join(blocks)


def source_description(r):
    name=Path(str(r.get('file','알 수 없는 파일'))).name
    if r.get('kind','').startswith('pdf_'):
        return f'{name} · PDF {r.get("page", "?")}페이지'
    if r.get('kind') in ('text_document','source_code'):
        return f'{name} · {r.get("line_start", "?")}–{r.get("line_end", "?")}줄'
    return f'{name} · {float(r.get("start") or 0):.0f}–{float(r.get("end") or 0):.0f}초'


def summarize_index(index):
    if getattr(index, 'catalog_summary', None) is not None:
        return dict(index.catalog_summary)
    docs={r['file'] for r in index.records if r.get('file')}
    pdf={r['file'] for r in index.records if r.get('kind','').startswith('pdf_')}
    vid={r['file'] for r in index.records if r.get('kind') in ('video','audio','transcript')}
    sources={r['file'] for r in index.records if r.get('kind') in ('text_document','source_code')}
    return {'items':len(index.records),'files':len(docs),'pdf':len(pdf),'video':len(vid),'text_code':len(sources)}
