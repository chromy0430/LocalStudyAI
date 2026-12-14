"""Export Unity Docs SQLite DB into clean Markdown files under E:\\LocalStudyAI\\documents\\unity_docs\\<version>.

- Manual pages -> manual/<relative_slug>.md (3,496 files)
- Scripting API pages -> api/<Namespace>/<ClassName>.md (5,483 class-grouped files containing all 35,607 member pages)
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

WIN_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}
INVALID_CHARS_RE = re.compile(r'[<>:"|?*\x00-\x1f]')


def sanitize_segment(seg: str) -> str:
    cleaned = INVALID_CHARS_RE.sub("_", seg).strip(" .")
    if not cleaned:
        cleaned = "index"
    if cleaned.lower() in WIN_RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned[:120]


def sanitize_rel_path(rel: str) -> Path:
    parts = [sanitize_segment(p) for p in rel.replace("\\", "/").split("/") if p]
    if not parts:
        return Path("doc.md")
    return Path(*parts)


def demote_headings(md: str) -> str:
    """Demote # -> ## inside member sections merged under a class file."""
    out = []
    in_fence = False
    for line in md.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence and line.startswith("#"):
            m = re.match(r"^(#{1,5})(\s+.*)$", line)
            if m:
                out.append("#" + m.group(1) + m.group(2))
                continue
        out.append(line)
    return "\n".join(out)


def export_markdown(db_path: Path, out_root: Path) -> None:
    t0 = time.time()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    manual_dir = out_root / "manual"
    api_dir = out_root / "api"
    manual_dir.mkdir(parents=True, exist_ok=True)
    api_dir.mkdir(parents=True, exist_ok=True)

    # 1. Export Manual pages
    manual_rows = conn.execute(
        "SELECT slug, markdown FROM docs WHERE section='manual' ORDER BY slug"
    ).fetchall()
    manual_written = 0
    for row in manual_rows:
        rel = row["slug"]
        if rel.startswith("Manual/"):
            rel = rel[len("Manual/"):]
        target = manual_dir / sanitize_rel_path(rel)
        target = target.with_suffix(".md")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(row["markdown"] + "\n", encoding="utf-8")
        manual_written += 1

    # 2. Group Scripting API pages by parent_slug
    api_rows = conn.execute(
        """
        SELECT slug, parent_slug, title, namespace, class_name, member_name, markdown
        FROM docs
        WHERE section='api'
        ORDER BY parent_slug, CASE WHEN member_name='' THEN 0 ELSE 1 END, member_name, slug
        """
    ).fetchall()

    grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in api_rows:
        grouped[row["parent_slug"] or row["slug"]].append(row)

    api_written = 0
    used_paths: set[Path] = set()
    for parent_slug, rows in grouped.items():
        head = rows[0]
        ns = (head["namespace"] or "").strip() or "Global"
        # Pick top-level namespace directory so folder tree stays clean and shallow
        ns_folder = sanitize_segment(ns.split(".")[0] if "." in ns else ns)
        stem = parent_slug
        if stem.startswith("ScriptReference/"):
            stem = stem[len("ScriptReference/"):]
        fname = sanitize_segment(stem.replace("/", ".")) + ".md"
        target = api_dir / ns_folder / fname
        if target in used_paths:
            target = api_dir / ns_folder / f"{sanitize_segment(stem)}_{api_written}.md"
        used_paths.add(target)
        target.parent.mkdir(parents=True, exist_ok=True)

        parts: list[str] = []
        has_overview = any(r["member_name"] == "" for r in rows)
        if not has_overview:
            cls_title = head["class_name"] or stem
            parts.append(f"# {cls_title}\n\nNamespace: {ns}\n")

        for r in rows:
            if r["member_name"] == "":
                parts.append(r["markdown"])
            else:
                parts.append(demote_headings(r["markdown"]))

        combined = "\n\n---\n\n".join(p.strip() for p in parts if p.strip()) + "\n"
        target.write_text(combined, encoding="utf-8")
        api_written += 1

    conn.close()
    elapsed = time.time() - t0
    print(
        f"Exported Unity Markdown in {elapsed:.1f}s:\n"
        f"  Manual files    : {manual_written:,} -> {manual_dir}\n"
        f"  API class files : {api_written:,} (covering {len(api_rows):,} API pages) -> {api_dir}\n"
        f"  Total MD files  : {manual_written + api_written:,}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Unity Docs DB to LocalStudyAI documents/ Markdown")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(r"E:\LocalStudyAI\index\unity_docs\unity_docs_6000.3.db"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(r"E:\LocalStudyAI\documents\unity_docs\6000.3"),
    )
    args = parser.parse_args()
    export_markdown(args.db, args.out)


if __name__ == "__main__":
    main()
