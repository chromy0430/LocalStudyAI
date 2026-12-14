"""Fast local query CLI & library for the Unity Docs SQLite FTS5 index.

Usable directly from terminal, LocalStudyAI tooling, MCP servers, or Code Mode scripts.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(r"E:\LocalStudyAI\index\unity_docs\unity_docs_6000.3.db")


def search_docs(
    query: str,
    *,
    db_path: Path = DEFAULT_DB,
    section: str | None = None,
    limit: int = 10,
) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    sql = """
        SELECT d.slug, d.section, d.title, d.namespace, d.class_name, d.member_name,
               d.breadcrumbs, d.url, d.summary, bm25(docs_fts) AS rank
        FROM docs_fts
        JOIN docs d ON docs_fts.rowid = d.id
        WHERE docs_fts MATCH ?
    """
    params: list[object] = [query]
    if section in ("manual", "api"):
        sql += " AND d.section = ?"
        params.append(section)
    sql += " ORDER BY rank LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return rows


def get_doc(slug_or_symbol: str, *, db_path: Path = DEFAULT_DB) -> dict | None:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM docs WHERE slug = ? OR title = ? LIMIT 1",
        (slug_or_symbol, slug_or_symbol),
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM docs WHERE slug = ? OR slug = ? LIMIT 1",
            (f"ScriptReference/{slug_or_symbol}", f"Manual/{slug_or_symbol}"),
        ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_class_members(class_name: str, *, db_path: Path = DEFAULT_DB, limit: int = 100) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT slug, title, namespace, member_name, url, summary
            FROM docs
            WHERE section='api' AND (class_name = ? OR parent_slug = ?)
            ORDER BY CASE WHEN member_name='' THEN 0 ELSE 1 END, member_name
            LIMIT ?
            """,
            (class_name, f"ScriptReference/{class_name}", limit),
        ).fetchall()
    ]
    conn.close()
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Query Unity 6000.3 local SQLite FTS5 documentation DB")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--json", action="store_true", dest="as_json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="Full-text FTS5 search")
    p_search.add_argument("query")
    p_search.add_argument("--section", choices=["manual", "api"])
    p_search.add_argument("--limit", type=int, default=10)

    p_get = sub.add_parser("get", help="Get full Markdown by slug or symbol (e.g. Rigidbody.AddForce)")
    p_get.add_argument("target")

    p_cls = sub.add_parser("class", help="List members of a Unity API class")
    p_cls.add_argument("class_name")
    p_cls.add_argument("--limit", type=int, default=100)

    args = parser.parse_args()
    if args.cmd == "search":
        res = search_docs(args.query, db_path=args.db, section=args.section, limit=args.limit)
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            for i, r in enumerate(res, 1):
                print(f"{i}. [{r['section']}] {r['title']} ({r['slug']})")
                if r["summary"]:
                    print(f"   {r['summary'][:160]}")
    elif args.cmd == "get":
        res = get_doc(args.target, db_path=args.db)
        if not res:
            raise SystemExit(f"Not found: {args.target}")
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(res["markdown"])
    elif args.cmd == "class":
        res = get_class_members(args.class_name, db_path=args.db, limit=args.limit)
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            for r in res:
                print(f"- {r['title']} ({r['slug']}): {r['summary'][:120]}")


if __name__ == "__main__":
    main()
