"""High-throughput GPU batch embedder for Unity Docs -> LocalStudyAI Studio.

100% compatible with LocalStudyAI Studio's native format:
- Uses google/embeddinggemma-2 (768-dim float32, L2-normalized, prompt_name='Document')
- Uses studio_indexer's exact chunking (line_chunks), record schema, and SHA-256 fingerprint
- Publishes append-only generations via studio_core.storage.publish_update() under index_lock
- Updates index/studio/manifest.json atomically so studio_indexer.py skips already-indexed files
- Never rewrites or deletes any existing LocalStudyAI vectors or records
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(r"E:\LocalStudyAI")
STUDIO_APP_DIR = ROOT / "LocalStudyAI_Studio"
sys.path.insert(0, str(STUDIO_APP_DIR))

os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
os.environ.setdefault("HF_HUB_CACHE", str(ROOT / "models" / "huggingface" / "hub"))
os.environ.setdefault("TORCH_HOME", str(ROOT / "models" / "torch"))

from studio_core.common import STUDIO_DIR, atomic_json  # noqa: E402
from studio_core.index_lock import index_lock  # noqa: E402
from studio_core.storage import publish_update  # noqa: E402
from studio_indexer import (  # noqa: E402
    VERSION,
    fingerprint,
    line_chunks,
    read_source_text,
    source_file_info,
)


def load_manifest() -> dict:
    manifest_path = STUDIO_DIR / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"version": VERSION, "files": {}, "failed": {}}
    if manifest.get("version") != VERSION:
        raise ValueError(
            f"LocalStudyAI manifest version mismatch: {manifest.get('version')} != {VERSION}"
        )
    manifest.setdefault("files", {})
    manifest.setdefault("failed", {})
    return manifest


def pending_files(doc_root: Path, section: str, manifest: dict) -> tuple[list[Path], int]:
    if section == "manual":
        targets = sorted((doc_root / "manual").rglob("*.md"))
    elif section == "api":
        targets = sorted((doc_root / "api").rglob("*.md"))
    else:
        # Process manual first, then api
        targets = sorted((doc_root / "manual").rglob("*.md")) + sorted((doc_root / "api").rglob("*.md"))

    entries = manifest.get("files", {})
    failed = manifest.get("failed", {})
    todo: list[Path] = []
    skipped = 0
    for p in targets:
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        stat = source_file_info(p)
        existing = entries.get(rel)
        if (
            existing
            and existing.get("size") == stat["size"]
            and existing.get("mtime_ns") == stat["mtime_ns"]
            and existing.get("mode") in ("legacy", "studio")
            and rel not in failed
        ):
            skipped += 1
            continue
        todo.append(p)
    return todo, skipped


def flush_generation(
    batch_vectors: list[np.ndarray],
    batch_records: list[dict],
    batch_manifest_entries: dict[str, dict],
) -> int:
    if not batch_records:
        return 0
    matrix = np.concatenate(batch_vectors, axis=0).astype(np.float32)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)
    with index_lock(STUDIO_DIR):
        published = publish_update(STUDIO_DIR, matrix, batch_records)
        manifest = load_manifest()
        entries = manifest["files"]
        failed = manifest["failed"]
        for rel, meta in batch_manifest_entries.items():
            entries[rel] = meta
            failed.pop(rel, None)
        atomic_json(STUDIO_DIR / "manifest.json", manifest)
    return published


def run_embedding(
    doc_root: Path,
    section: str,
    batch_size: int,
    publish_every_chunks: int,
    use_bf16: bool,
) -> None:
    manifest = load_manifest()
    todo, skipped = pending_files(doc_root, section, manifest)
    print(
        f"Section={section} | Pending={len(todo):,} files | Already indexed={skipped:,} files",
        flush=True,
    )
    if not todo:
        print("Nothing to embed — all target Unity docs are already indexed in LocalStudyAI!", flush=True)
        return

    import torch
    from sentence_transformers import SentenceTransformer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading google/embeddinggemma-2 on {device} (batch_size={batch_size}, bf16={use_bf16})...", flush=True)
    t_load = time.time()
    model_kwargs = {}
    if device == "cuda" and use_bf16 and torch.cuda.is_bf16_supported():
        model_kwargs["dtype"] = torch.bfloat16
    model = SentenceTransformer("google/embeddinggemma-2", device=device, model_kwargs=model_kwargs or None)
    model.max_seq_length = 768
    print(f"Model ready in {time.time() - t_load:.1f}s (max_seq_length={model.max_seq_length})", flush=True)

    t0 = time.time()
    total_chunks_done = 0
    total_files_done = 0
    total_published = 0

    gen_vectors: list[np.ndarray] = []
    gen_records: list[dict] = []
    gen_manifest: dict[str, dict] = {}
    gen_chunk_count = 0

    # Accumulate across files up to encode_window chunks for maximum GPU utilization
    encode_window = max(batch_size * 16, 256)
    buf_payloads: list[str] = []
    buf_records: list[dict] = []
    buf_manifest: dict[str, dict] = {}

    def encode_buffer() -> None:
        nonlocal total_chunks_done, gen_chunk_count
        if not buf_payloads:
            return
        try:
            with torch.inference_mode():
                vecs = model.encode(
                    buf_payloads,
                    prompt_name="Document",
                    batch_size=batch_size,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            fallback_bs = max(4, batch_size // 3)
            print(f"  [WARN] CUDA OOM at batch_size={batch_size}, retrying chunk window with batch_size={fallback_bs}", flush=True)
            with torch.inference_mode():
                vecs = model.encode(
                    buf_payloads,
                    prompt_name="Document",
                    batch_size=fallback_bs,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
        arr = np.asarray(vecs, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        gen_vectors.append(arr)
        gen_records.extend(buf_records)
        gen_manifest.update(buf_manifest)
        n = len(buf_records)
        total_chunks_done += n
        gen_chunk_count += n
        buf_payloads.clear()
        buf_records.clear()
        buf_manifest.clear()

    for idx, path in enumerate(todo, 1):
        rel = path.relative_to(ROOT).as_posix()
        text = read_source_text(path)
        chunks = list(line_chunks(text))
        if not chunks:
            continue
        stat = source_file_info(path)
        sig = fingerprint(path)
        for ci, (begin, finish, content) in enumerate(chunks):
            buf_payloads.append(f"file: {path.name} | type: text_document | lines: {begin}-{finish}\n{content}")
            buf_records.append(
                {
                    "kind": "text_document",
                    "file": rel,
                    "page": None,
                    "start": None,
                    "end": None,
                    "line_start": begin,
                    "line_end": finish,
                    "chunk_index": ci,
                    "language": "md",
                    "text": content,
                    "preview": None,
                }
            )
        buf_manifest[rel] = {"mode": "studio", "signature": sig, **stat}
        total_files_done += 1

        if len(buf_payloads) >= encode_window:
            encode_buffer()
            elapsed = max(time.time() - t0, 1e-6)
            rate = total_chunks_done / elapsed
            pct = (idx / len(todo)) * 100.0
            print(
                f"  [{pct:5.1f}%] files {idx:,}/{len(todo):,} | chunks {total_chunks_done:,} "
                f"| {rate:.1f} chunks/s | elapsed {elapsed/60:.1f}m",
                flush=True,
            )

        if gen_chunk_count >= publish_every_chunks:
            encode_buffer()
            pub = flush_generation(gen_vectors, gen_records, gen_manifest)
            total_published += pub
            print(
                f"  >>> Published checkpoint generation: +{pub:,} chunks "
                f"(cumulative published: {total_published:,}, {len(gen_manifest):,} files)",
                flush=True,
            )
            gen_vectors.clear()
            gen_records.clear()
            gen_manifest.clear()
            gen_chunk_count = 0
            if device == "cuda":
                torch.cuda.empty_cache()

    # Final flush
    encode_buffer()
    if gen_records:
        pub = flush_generation(gen_vectors, gen_records, gen_manifest)
        total_published += pub
        print(
            f"  >>> Published final generation: +{pub:,} chunks "
            f"(cumulative published: {total_published:,}, {len(gen_manifest):,} files)",
            flush=True,
        )

    elapsed = time.time() - t0
    print(
        f"\nALL DONE in {elapsed/60:.1f} min ({elapsed:.1f}s)!\n"
        f"  Files embedded  : {total_files_done:,}\n"
        f"  Chunks published: {total_published:,}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch embed Unity Docs into LocalStudyAI Studio index")
    parser.add_argument(
        "--doc-root",
        type=Path,
        default=ROOT / "documents" / "unity_docs" / "6000.3",
    )
    parser.add_argument("--section", choices=["all", "manual", "api"], default="all")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--publish-every", type=int, default=12000)
    parser.add_argument("--no-bf16", action="store_true")
    args = parser.parse_args()
    run_embedding(
        args.doc_root,
        args.section,
        args.batch_size,
        args.publish_every,
        use_bf16=not args.no_bf16,
    )


if __name__ == "__main__":
    main()
