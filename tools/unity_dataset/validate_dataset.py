"""Strict validator for Gemma 4 Unity 6000.3 SFT & Tool-Calling dataset."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_DIR = Path(r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3")
MAX_CHARS = 18500


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            s = raw.strip()
            if not s:
                continue
            try:
                rows.append(json.loads(s))
            except json.JSONDecodeError as exc:
                raise AssertionError(f"{path.name}:{line_no}: invalid JSON: {exc}") from exc
    return rows


def _validate_tool_args(name: str, args: Any, schema_map: dict[str, dict[str, Any]], ctx: str) -> None:
    assert name in schema_map, f"{ctx}: unknown tool '{name}'"
    assert isinstance(args, dict), f"{ctx}: tool arguments must be a dict, got {type(args).__name__}"
    params = schema_map[name]
    props = params.get("properties") or {}
    required = params.get("required") or []

    for req in required:
        assert req in args, f"{ctx}: tool '{name}' missing required arg '{req}'"

    for k, v in args.items():
        if k not in props:
            raise AssertionError(f"{ctx}: tool '{name}' unexpected arg '{k}'")
        prop_spec = props[k]
        if "enum" in prop_spec:
            assert v in prop_spec["enum"], f"{ctx}: tool '{name}' arg '{k}'={v!r} not in enum {prop_spec['enum']}"


def _validate_row(row: dict[str, Any], schema_map: dict[str, dict[str, Any]], split_name: str, idx: int) -> None:
    ctx = f"{split_name}[{idx}]"
    for key in ("id", "category", "lang", "source_key", "messages"):
        assert key in row and row[key], f"{ctx}: missing or empty '{key}'"

    msgs = row["messages"]
    assert isinstance(msgs, list) and len(msgs) >= 3, f"{ctx}: messages must be list of len >= 3"
    assert len(json.dumps(msgs, ensure_ascii=False)) <= MAX_CHARS, f"{ctx}: exceeds {MAX_CHARS} chars"

    assert msgs[0].get("role") == "system" and msgs[0].get("content"), f"{ctx}: messages[0] must be non-empty system"
    assert msgs[-1].get("role") == "assistant", f"{ctx}: last message must be assistant"
    assert str(msgs[-1].get("content", "")).strip(), f"{ctx}: last assistant message must have non-empty content"
    assert not msgs[-1].get("tool_calls"), f"{ctx}: last assistant message must not have dangling tool_calls"

    i = 1
    saw_user = False
    while i < len(msgs):
        m = msgs[i]
        role = m.get("role")
        if role == "user":
            assert str(m.get("content", "")).strip(), f"{ctx}: empty user message at {i}"
            saw_user = True
            i += 1
            assert i < len(msgs) and msgs[i].get("role") == "assistant", f"{ctx}: user at {i-1} must be followed by assistant"
        elif role == "assistant":
            tool_calls = m.get("tool_calls") or []
            if tool_calls:
                assert isinstance(tool_calls, list), f"{ctx}: tool_calls must be list"
                expected: list[tuple[str, str]] = []
                for tc in tool_calls:
                    cid = tc.get("id")
                    fn = tc.get("function") or {}
                    tname = fn.get("name", "")
                    targs = fn.get("arguments")
                    assert cid and tc.get("type") == "function", f"{ctx}: malformed tool_call at {i}"
                    _validate_tool_args(tname, targs, schema_map, ctx)
                    expected.append((cid, tname))
                i += 1
                for cid, tname in expected:
                    assert i < len(msgs) and msgs[i].get("role") == "tool", f"{ctx}: missing tool response for {cid}"
                    tm = msgs[i]
                    assert tm.get("tool_call_id") == cid, f"{ctx}: tool_call_id mismatch {tm.get('tool_call_id')} != {cid}"
                    assert tm.get("name") == tname, f"{ctx}: tool name mismatch {tm.get('name')} != {tname}"
                    tcontent = tm.get("content", "")
                    assert isinstance(tcontent, str) and tcontent.strip(), f"{ctx}: empty tool content"
                    try:
                        json.loads(tcontent)
                    except json.JSONDecodeError as exc:
                        raise AssertionError(f"{ctx}: tool content not valid JSON: {exc}") from exc
                    i += 1
                assert i < len(msgs) and msgs[i].get("role") == "assistant", f"{ctx}: tool responses must be followed by assistant"
            else:
                assert str(m.get("content", "")).strip(), f"{ctx}: plain assistant message at {i} is empty"
                i += 1
        else:
            raise AssertionError(f"{ctx}: unexpected role '{role}' at index {i}")

    assert saw_user, f"{ctx}: conversation never contained a user turn"


def validate_all(data_dir: Path) -> None:
    tools_path = data_dir / "tools_schema.json"
    assert tools_path.is_file(), f"Missing {tools_path}"
    tools = json.loads(tools_path.read_text(encoding="utf-8"))
    assert isinstance(tools, list) and len(tools) == 9, f"Expected 9 tools, got {len(tools)}"
    schema_map = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    print(f"[PASS] Loaded tools_schema.json ({len(schema_map)} tools)")

    splits: dict[str, list[dict[str, Any]]] = {}
    for fname in ("train.jsonl", "val.jsonl", "train_poc_1500.jsonl"):
        p = data_dir / fname
        assert p.is_file(), f"Missing split file: {p}"
        rows = _load_jsonl(p)
        assert len(rows) > 0, f"{fname} is empty"
        for idx, row in enumerate(rows):
            _validate_row(row, schema_map, fname, idx)
        splits[fname] = rows
        print(f"[PASS] {fname}: {len(rows):,} rows passed all schema, turn, tool-arg, enum, JSON, and length checks")

    train_keys = {r["source_key"] for r in splits["train.jsonl"]}
    val_keys = {r["source_key"] for r in splits["val.jsonl"]}
    overlap_keys = train_keys & val_keys
    assert not overlap_keys, f"Leakage detected! Overlapping source_keys: {list(overlap_keys)[:10]}"

    train_prompts = {
        " ".join(next(m["content"] for m in r["messages"] if m["role"] == "user").split()).casefold()
        for r in splits["train.jsonl"]
    }
    val_prompts = {
        " ".join(next(m["content"] for m in r["messages"] if m["role"] == "user").split()).casefold()
        for r in splits["val.jsonl"]
    }
    overlap_prompts = train_prompts & val_prompts
    assert not overlap_prompts, f"Prompt leakage detected: {len(overlap_prompts)} identical prompts"
    print(f"[PASS] Zero leakage verified (source_key overlap=0, prompt overlap=0)")
    print("\nALL DATASET VALIDATIONS PASSED!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate Gemma 4 Unity 6000.3 dataset")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    try:
        validate_all(args.dir)
    except AssertionError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
