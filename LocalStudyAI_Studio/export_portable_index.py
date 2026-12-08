"""Export a compact read-only float16 + gzip search bundle for remote/cloud deployment."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import sys
import uuid

import numpy as np

APP = Path(__file__).resolve().parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from studio_core.search import load_combined


def export_portable(out_dir: Path) -> dict:
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    index = load_combined()

    total_rows, dim = index.vectors.shape
    vec_tmp = out_dir / f'vectors.{uuid.uuid4().hex}.npy.tmp'
    rec_tmp = out_dir / f'records.{uuid.uuid4().hex}.json.gz.tmp'
    man_tmp = out_dir / f'manifest.{uuid.uuid4().hex}.json.tmp'

    # Materialize compact normalized float16 matrix in chunked slices to keep peak RAM bounded.
    compact_vecs = np.empty((total_rows, dim), dtype=np.float16)
    offset = 0
    for vectors, keep in index.vectors.blocks:
        for start in range(0, len(keep), 8192):
            sel = keep[start:start + 8192]
            block = np.asarray(vectors[sel], dtype=np.float32)
            norms = np.sqrt(np.einsum('ij,ij->i', block, block))[:, None]
            block = block / np.maximum(norms, 1e-8)
            compact_vecs[offset:offset + len(sel)] = block.astype(np.float16)
            offset += len(sel)

    try:
        with vec_tmp.open('wb') as stream:
            np.save(stream, compact_vecs, allow_pickle=False)
        compact_records = [
            {k: v for k, v in row.items() if k not in ('vector', 'embedding')}
            for row in index.records
        ]
        with gzip.open(rec_tmp, 'wt', encoding='utf-8', compresslevel=6) as gz:
            json.dump(compact_records, gz, ensure_ascii=False, separators=(',', ':'))

        os.replace(vec_tmp, out_dir / 'vectors.npy')
        os.replace(rec_tmp, out_dir / 'records.json.gz')
        manifest = {
            'format': 'localstudyai-portable-v1',
            'dtype': 'float16',
            'records': total_rows,
            'dim': dim,
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'vectors_bytes': (out_dir / 'vectors.npy').stat().st_size,
            'records_gz_bytes': (out_dir / 'records.json.gz').stat().st_size,
        }
        man_tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(man_tmp, out_dir / 'manifest.json')
        return manifest
    finally:
        for tmp in (vec_tmp, rec_tmp, man_tmp):
            tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Export compact float16 + gzip search index bundle.')
    parser.add_argument('--out', required=True, help='Destination folder for the portable search bundle.')
    args = parser.parse_args()
    info = export_portable(Path(args.out))
    total_mb = (info['vectors_bytes'] + info['records_gz_bytes']) / (1024 * 1024)
    print(f"[완료] {info['records']:,}개 항목 · {total_mb:.1f} MB 경량 번들 생성 → {args.out}")


if __name__ == '__main__':
    main()
