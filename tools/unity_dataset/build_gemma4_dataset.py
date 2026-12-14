"""Build Gemma 4 Unity 6000.3 SFT & Tool-Calling dataset splits.

Outputs under E:\\LocalStudyAI\\datasets\\gemma4_unity_6000.3\\:
  - tools_schema.json
  - system_prompt.txt
  - train.jsonl
  - val.jsonl
  - train_poc_1500.jsonl
  - dataset_stats.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import generators as gen  # noqa: E402
from schema_export import export_schemas  # noqa: E402

DEFAULT_DB = Path(r"E:\LocalStudyAI\index\unity_docs\unity_docs_6000.3.db")
DEFAULT_OUT = Path(r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3")
DEFAULT_TRACES = Path(r"E:\LocalStudyAI\work\unity_agent_traces")


def _atomic_write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def deduplicate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    kept: list[dict[str, Any]] = []
    for r in rows:
        user_msg = next((m["content"] for m in r["messages"] if m["role"] == "user"), "")
        norm = " ".join(user_msg.split()).casefold()
        key = (r["category"], norm)
        if key in seen:
            continue
        seen.add(key)
        kept.append(r)
    return kept


def stratified_group_split(
    rows: list[dict[str, Any]],
    rng: random.Random,
    val_ratio: float = 0.05,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split train/val by source_key within each (category, lang) stratum to prevent leakage."""
    buckets: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        buckets[(r["category"], r["lang"])][r["source_key"]].append(r)

    train: list[dict[str, Any]] = []
    val: list[dict[str, Any]] = []

    for (_cat, _lang), group_map in sorted(buckets.items()):
        keys = list(group_map.keys())
        rng.shuffle(keys)
        total_in_stratum = sum(len(group_map[k]) for k in keys)
        target_val = max(1, int(round(total_in_stratum * val_ratio)))
        val_count = 0
        for k in keys:
            grp = group_map[k]
            if val_count < target_val:
                val.extend(grp)
                val_count += len(grp)
            else:
                train.extend(grp)

    # Secondary safety check: if any source_key exists across strata, force all copies to val or train
    val_keys = {r["source_key"] for r in val}
    clean_train: list[dict[str, Any]] = []
    for r in train:
        if r["source_key"] in val_keys:
            val.append(r)
        else:
            clean_train.append(r)

    rng.shuffle(clean_train)
    rng.shuffle(val)
    return clean_train, val


def stratified_sample(rows: list[dict[str, Any]], rng: random.Random, n: int) -> list[dict[str, Any]]:
    if len(rows) <= n:
        out = list(rows)
        rng.shuffle(out)
        return out

    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        strata[(r["category"], r["lang"])].append(r)

    total = len(rows)
    picked: list[dict[str, Any]] = []
    remainders: list[dict[str, Any]] = []
    for key in sorted(strata.keys()):
        bucket = list(strata[key])
        rng.shuffle(bucket)
        quota = max(1, int(round(n * (len(bucket) / total))))
        picked.extend(bucket[:quota])
        remainders.extend(bucket[quota:])

    if len(picked) > n:
        rng.shuffle(picked)
        picked = picked[:n]
    elif len(picked) < n:
        rng.shuffle(remainders)
        picked.extend(remainders[: n - len(picked)])

    rng.shuffle(picked)
    return picked


def compute_stats(splits: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    for split_name, rows in splits.items():
        cat_counts = Counter(r["category"] for r in rows)
        lang_counts = Counter(r["lang"] for r in rows)
        lengths = sorted(len(json.dumps(r["messages"], ensure_ascii=False)) for r in rows)
        tool_counts = [
            sum(len(m.get("tool_calls") or []) for m in r["messages"])
            for r in rows
        ]
        n = len(rows)
        p95 = lengths[min(n - 1, int(0.95 * n))] if n else 0
        stats[split_name] = {
            "count": n,
            "categories": dict(sorted(cat_counts.items())),
            "languages": dict(sorted(lang_counts.items())),
            "chars_avg": round(sum(lengths) / n, 1) if n else 0,
            "chars_p95": p95,
            "chars_max": lengths[-1] if n else 0,
            "tool_calls_avg": round(sum(tool_counts) / n, 2) if n else 0,
        }
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Gemma 4 Unity 6000.3 dataset")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--traces", type=Path, default=DEFAULT_TRACES)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--poc-size", type=int, default=1500)
    parser.add_argument("--api-count", type=int, default=2400)
    parser.add_argument("--manual-count", type=int, default=1100)
    parser.add_argument("--codemode-count", type=int, default=1600)
    parser.add_argument("--error-count", type=int, default=1000)
    parser.add_argument("--direct-count", type=int, default=900)
    args = parser.parse_args()

    t0 = time.time()
    rng = random.Random(args.seed)

    system_prompt, tools = export_schemas(args.out)
    print(f"Exported {len(tools)} tools schema to {args.out}", flush=True)

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    try:
        all_rows: list[dict[str, Any]] = []
        steps = [
            ("doc_grounded_api_coding", gen.generate_doc_grounded_api_coding, args.api_count),
            ("manual_workflow_guides", gen.generate_manual_workflow_guides, args.manual_count),
            ("editor_csharp_codemode", gen.generate_editor_csharp_codemode, args.codemode_count),
            ("error_recovery_trajectories", gen.generate_error_recovery_trajectories, args.error_count),
            ("direct_unity6_qa", gen.generate_direct_unity6_qa, args.direct_count),
        ]
        for label, fn, count in steps:
            t_cat = time.time()
            rows = fn(conn, rng, system_prompt, target_count=count)
            print(f"  Generated {label:30s}: {len(rows):4d} rows ({time.time() - t_cat:.1f}s)", flush=True)
            all_rows.extend(rows)

        imported = gen.import_recorded_sessions(args.traces, system_prompt)
        if imported:
            print(f"  Imported live agent traces          : {len(imported):4d} rows", flush=True)
            all_rows.extend(imported)
    finally:
        conn.close()

    deduped = deduplicate(all_rows)
    print(f"Deduplicated: {len(all_rows):,} -> {len(deduped):,} rows", flush=True)

    train_rows, val_rows = stratified_group_split(deduped, rng, val_ratio=0.05)
    poc_rows = stratified_sample(train_rows, rng, args.poc_size)

    _atomic_write_jsonl(args.out / "train.jsonl", train_rows)
    _atomic_write_jsonl(args.out / "val.jsonl", val_rows)
    _atomic_write_jsonl(args.out / "train_poc_1500.jsonl", poc_rows)

    stats = compute_stats({"train": train_rows, "val": val_rows, "train_poc_1500": poc_rows})
    _atomic_write_json(args.out / "dataset_stats.json", stats)

    print(f"\nDataset build completed in {time.time() - t0:.1f}s:")
    for name, s in stats.items():
        print(
            f"  {name:15s}: {s['count']:5d} rows | avg_chars={s['chars_avg']} | "
            f"p95={s['chars_p95']} | max={s['chars_max']} | avg_tools={s['tool_calls_avg']}"
        )


if __name__ == "__main__":
    main()
