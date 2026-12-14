"""Parse Unity official offline documentation ZIP into SQLite FTS5 DB + JSONL corpus.

Reads directly from UnityDocumentation.zip without extracting tens of thousands of tiny HTML files.
Produces:
  1. SQLite DB with FTS5 full-text search and exact class/member/namespace indexes
  2. Clean JSONL corpus for downstream RAG and Gemma 4 fine-tuning dataset pipelines
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sqlite3
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

SKIP_TAGS = {"script", "style", "form", "input", "textarea", "select", "button", "noscript", "svg"}
SKIP_CLASS_TOKENS = {
    "nextprev",
    "suggest",
    "suggest-wrap",
    "scrolltofeedback",
    "switch-link",
    "search-words",
    "version-switcher",
    "otherversionscontent",
    "lang-switcher",
    "feedback",
    "copy-btn",
    "tooltiptext",
    "tip",
    "hide",
}

MULTI_BLANK_RE = re.compile(r"\n{3,}")
INLINE_SPACE_RE = re.compile(r"[ \t]+")
TITLE_PREFIX_RE = re.compile(r"^Unity\s*-\s*(Manual|Scripting API):\s*", re.IGNORECASE)
NAMESPACE_RE = re.compile(
    r"\b(?:class|struct|enum|interface|delegate|namespace)\s+in\s+([A-Za-z0-9_.]+)",
    re.IGNORECASE,
)
INHERITS_RE = re.compile(r"Inherits\s+from:\s*([A-Za-z0-9_.<>]+)", re.IGNORECASE)
IMPLEMENTED_RE = re.compile(r"Implemented\s+in:\s*([A-Za-z0-9_.]+)", re.IGNORECASE)


def _attr_dict(attrs: list[tuple[str, str | None]]) -> dict[str, str]:
    return {k.lower(): (v or "") for k, v in attrs}


def _has_skip_class(class_str: str) -> bool:
    if not class_str:
        return False
    tokens = {t.strip().lower() for t in class_str.split() if t.strip()}
    return bool(tokens & SKIP_CLASS_TOKENS)


class UnityHtmlToMarkdown(HTMLParser):
    """Lightweight streaming HTML-to-Markdown parser tailored to Unity 6000.x docs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.in_pre = 0
        self.in_code = 0
        self.in_heading = 0
        self.in_h1 = False
        self.h1_text_parts: list[str] = []
        self.h1_parent_href: str = ""
        self.h1_parent_text: str = ""
        self.in_h1_link = False

        self.in_breadcrumbs = False
        self.breadcrumbs_depth = 0
        self.breadcrumbs: list[str] = []
        self.cur_crumb: list[str] = []

        self.in_cl_meta = False
        self.cl_meta_parts: list[str] = []
        self.cl_meta_lines: list[str] = []

        self.in_signature = False
        self.sig_depth = 0
        self.sig_parts: list[str] = []

        # Table buffering
        self.in_table = False
        self.table_rows: list[list[str]] = []
        self.cur_row: list[str] | None = None
        self.cur_cell: list[str] | None = None
        self.in_li = 0

    def _emit(self, text: str) -> None:
        if self.cur_cell is not None:
            self.cur_cell.append(text)
        else:
            self.parts.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        ad = _attr_dict(attrs)
        cls = ad.get("class", "")
        el_id = ad.get("id", "").lower()

        if self.skip_depth > 0:
            self.skip_depth += 1
            return

        if tag in SKIP_TAGS or _has_skip_class(cls) or el_id in {"_leavefeedback", "otherversionscontent"}:
            self.skip_depth = 1
            return

        # Breadcrumbs container
        if tag == "div" and "breadcrumbs" in cls.split():
            self.in_breadcrumbs = True
            self.breadcrumbs_depth = 1
            return
        if self.in_breadcrumbs:
            self.breadcrumbs_depth += 1
            if tag == "li":
                self.cur_crumb = []
            return

        # ScriptReference metadata line: class in UnityEngine / Inherits from: ...
        if tag == "p" and "cl" in cls.split():
            self.in_cl_meta = True
            self.cl_meta_parts = []
            return

        # ScriptReference signature box
        if tag == "div" and ("signature-cs" in cls.lower() or "sig-block" in cls.lower()):
            self.in_signature = True
            self.sig_depth = 1
            self.sig_parts = []
            return
        if self.in_signature:
            self.sig_depth += 1
            if tag in {"br", "h2", "h3", "div", "p"}:
                self.sig_parts.append("\n")
            return

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            self.in_heading = level
            if tag == "h1":
                self.in_h1 = True
                self.h1_text_parts = []
            self._emit(f"\n\n{'#' * level} ")
            return

        if self.in_h1 and tag == "a":
            href = ad.get("href", "")
            if href and href.endswith(".html") and not self.h1_parent_href:
                self.h1_parent_href = href
                self.in_h1_link = True
            return

        if tag == "pre":
            self.in_pre += 1
            lang = "csharp" if ("cs" in cls.lower() or "codeexample" in cls.lower()) else ""
            self._emit(f"\n\n```{lang}\n")
            return

        if tag == "code":
            if self.in_pre == 0:
                self.in_code += 1
                self._emit("`")
            return

        if tag == "br":
            if self.in_pre > 0:
                self._emit("\n")
            elif self.cur_cell is not None:
                self._emit(" ")
            else:
                self._emit("\n")
            return

        if tag == "table":
            self.in_table = True
            self.table_rows = []
            return
        if self.in_table:
            if tag == "tr":
                self.cur_row = []
            elif tag in {"th", "td"}:
                self.cur_cell = []
            return

        if tag == "p":
            self._emit("\n\n")
        elif tag == "li":
            self.in_li += 1
            indent = "  " * max(0, self.in_li - 1)
            self._emit(f"\n{indent}- ")
        elif tag in {"ul", "ol"}:
            self._emit("\n")
        elif tag in {"strong", "b"} and self.in_pre == 0 and self.in_heading == 0:
            self._emit("**")
        elif tag == "hr":
            self._emit("\n\n---\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip_depth > 0:
            self.skip_depth -= 1
            return

        if self.in_breadcrumbs:
            if tag == "li" and self.cur_crumb:
                text = " ".join("".join(self.cur_crumb).split()).strip()
                if text:
                    self.breadcrumbs.append(text)
                self.cur_crumb = []
            self.breadcrumbs_depth -= 1
            if self.breadcrumbs_depth <= 0:
                self.in_breadcrumbs = False
            return

        if self.in_cl_meta and tag == "p":
            line = " ".join("".join(self.cl_meta_parts).split()).strip()
            if line and line != "/":
                self.cl_meta_lines.append(line)
            self.in_cl_meta = False
            return

        if self.in_signature:
            self.sig_depth -= 1
            if tag in {"h2", "h3", "div", "p"}:
                self.sig_parts.append("\n")
            if self.sig_depth <= 0:
                self.in_signature = False
                sig = "".join(self.sig_parts).strip()
                sig = re.sub(r"^\s*Declaration\s*", "", sig, flags=re.IGNORECASE)
                sig = re.sub(r"[ \t]+\n", "\n", sig)
                sig = re.sub(r"\n{3,}", "\n\n", sig)
                if sig:
                    self._emit(f"\n\n```csharp\n{sig}\n```\n\n")
            return

        if self.in_h1_link and tag == "a":
            self.in_h1_link = False
            return

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.in_heading = 0
            if tag == "h1":
                self.in_h1 = False
            self._emit("\n\n")
            return

        if tag == "pre":
            if self.in_pre > 0:
                self.in_pre -= 1
                self._emit("\n```\n\n")
            return

        if tag == "code":
            if self.in_pre == 0 and self.in_code > 0:
                self.in_code -= 1
                self._emit("`")
            return

        if self.in_table:
            if tag in {"th", "td"} and self.cur_cell is not None:
                cell = " ".join("".join(self.cur_cell).split()).replace("|", "\\|").strip()
                if self.cur_row is not None:
                    self.cur_row.append(cell)
                self.cur_cell = None
            elif tag == "tr" and self.cur_row is not None:
                if any(c for c in self.cur_row):
                    self.table_rows.append(self.cur_row)
                self.cur_row = None
            elif tag == "table":
                self.in_table = False
                self._flush_table()
            return

        if tag == "p":
            self._emit("\n\n")
        elif tag == "li":
            self.in_li = max(0, self.in_li - 1)
        elif tag in {"strong", "b"} and self.in_pre == 0 and self.in_heading == 0:
            self._emit("**")

    def _flush_table(self) -> None:
        if not self.table_rows:
            return
        max_cols = max(len(r) for r in self.table_rows)
        if max_cols == 0:
            return
        lines = ["\n"]
        for idx, row in enumerate(self.table_rows):
            padded = row + [""] * (max_cols - len(row))
            lines.append("| " + " | ".join(padded) + " |")
            if idx == 0:
                lines.append("| " + " | ".join(["---"] * max_cols) + " |")
        lines.append("\n")
        self.parts.append("\n".join(lines))
        self.table_rows = []

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_breadcrumbs:
            self.cur_crumb.append(data)
            return
        if self.in_cl_meta:
            self.cl_meta_parts.append(data)
            return
        if self.in_signature:
            self.sig_parts.append(data)
            return
        if self.in_h1:
            self.h1_text_parts.append(data)
            if self.in_h1_link:
                self.h1_parent_text += data

        if self.in_pre > 0:
            self._emit(data)
        else:
            cleaned = INLINE_SPACE_RE.sub(" ", data.replace("\r", " ").replace("\n", " "))
            if cleaned:
                self._emit(cleaned)


def parse_unity_html(entry_name: str, raw_bytes: bytes, version: str) -> dict | None:
    """Parse one Unity Manual or ScriptReference HTML document."""
    raw = raw_bytes.decode("utf-8", errors="replace")

    # Skip redirects or search index helper pages
    base_name = entry_name.rsplit("/", 1)[-1]
    if base_name in {"30_search.html", "index.html", "40_search.html", "toc.html"}:
        return None
    if 'http-equiv="refresh"' in raw[:1500].lower():
        return None

    # Determine section and slug
    if "/Manual/" in entry_name:
        section = "manual"
        rel = entry_name.split("/Manual/", 1)[1]
    elif "/ScriptReference/" in entry_name:
        section = "api"
        rel = entry_name.split("/ScriptReference/", 1)[1]
    else:
        return None

    stem = rel[:-5] if rel.endswith(".html") else rel
    slug = f"{'Manual' if section == 'manual' else 'ScriptReference'}/{stem}"
    url = f"https://docs.unity3d.com/{version}/Documentation/{slug}.html"

    # Extract HTML <title>
    m_title = re.search(r"<title>(.*?)</title>", raw[:4000], re.IGNORECASE | re.DOTALL)
    html_title = html.unescape(m_title.group(1)).strip() if m_title else stem
    html_title = TITLE_PREFIX_RE.sub("", html_title).strip()

    # Slice content region between content-wrap and footer-wrapper
    start = raw.find('id="content-wrap"')
    if start < 0:
        start = raw.find("<body")
    if start < 0:
        return None
    start_gt = raw.find(">", start)
    if start_gt >= 0:
        start = start_gt + 1

    end = raw.find('class="footer-wrapper"', start)
    if end < 0:
        end = raw.find("</body>", start)
    if end < 0:
        end = len(raw)

    body_html = raw[start:end]

    parser = UnityHtmlToMarkdown()
    parser.feed(body_html)
    parser.close()

    h1_clean = " ".join("".join(parser.h1_text_parts).split()).strip()
    title = h1_clean or html_title or stem

    # Extract API metadata
    meta_joined = " | ".join(parser.cl_meta_lines)
    namespace = ""
    inherits = ""
    implemented_in = ""
    if meta_joined:
        m_ns = NAMESPACE_RE.search(meta_joined)
        if m_ns:
            namespace = m_ns.group(1).strip()
        m_inh = INHERITS_RE.search(meta_joined)
        if m_inh:
            inherits = m_inh.group(1).strip()
        m_imp = IMPLEMENTED_RE.search(meta_joined)
        if m_imp:
            implemented_in = m_imp.group(1).strip()

    # Determine class_name, parent_slug, member_name for ScriptReference
    class_name = ""
    parent_slug = ""
    member_name = ""
    if section == "api":
        if parser.h1_parent_href:
            parent_stem = parser.h1_parent_href.rsplit("/", 1)[-1]
            if parent_stem.endswith(".html"):
                parent_stem = parent_stem[:-5]
            parent_slug = f"ScriptReference/{parent_stem}"
            class_name = " ".join(parser.h1_parent_text.split()).strip() or parent_stem
            if h1_clean.startswith(class_name):
                member_name = h1_clean[len(class_name):].lstrip(".- ").strip()
            else:
                member_name = stem
        else:
            parent_slug = slug
            class_name = h1_clean or stem
            member_name = ""

    # Clean markdown output
    body_md = "".join(parser.parts)
    # Clean trailing spaces per line, preserve code blocks
    cleaned_lines: list[str] = []
    in_fence = False
    for line in body_md.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            cleaned_lines.append(line.strip())
            continue
        if in_fence:
            cleaned_lines.append(line.rstrip())
        else:
            s = line.strip()
            if s.startswith("#"):
                s = re.sub(r"^(#{1,6})\s+", r"\1 ", s)
            cleaned_lines.append(s)

    md_text = "\n".join(cleaned_lines)
    md_text = MULTI_BLANK_RE.sub("\n\n", md_text).strip()

    # Prepend concise structured metadata header for maximum RAG & LLM utility
    header_lines: list[str] = []
    if parser.breadcrumbs:
        header_lines.append(f"Category: {' > '.join(parser.breadcrumbs)}")
    if section == "api" and meta_joined:
        header_lines.append(f"API Info: {meta_joined}")
    header_lines.append(f"Source: {url}")

    if md_text.startswith("# "):
        first_nl = md_text.find("\n")
        if first_nl > 0:
            md_text = md_text[:first_nl] + "\n\n" + "\n".join(header_lines) + "\n\n" + md_text[first_nl:].lstrip()
        else:
            md_text = md_text + "\n\n" + "\n".join(header_lines)
    else:
        md_text = f"# {title}\n\n" + "\n".join(header_lines) + "\n\n" + md_text

    if len(md_text) < 40:
        return None

    # Extract short summary (first non-heading, non-metadata, non-fence paragraph)
    summary = ""
    for para in md_text.split("\n\n"):
        p = para.strip()
        if not p or p.startswith(("#", "```", "|", "Category:", "API Info:", "Source:")):
            continue
        summary = " ".join(p.split())[:300]
        break

    return {
        "version": version,
        "section": section,
        "slug": slug,
        "parent_slug": parent_slug,
        "title": title,
        "namespace": namespace,
        "class_name": class_name,
        "member_name": member_name,
        "inherits": inherits,
        "implemented_in": implemented_in,
        "breadcrumbs": " > ".join(parser.breadcrumbs),
        "url": url,
        "summary": summary,
        "markdown": md_text,
        "char_count": len(md_text),
    }


def _worker_batch(args: tuple[str, list[str], str]) -> list[dict]:
    zip_path, names, version = args
    results: list[dict] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in names:
            try:
                rec = parse_unity_html(name, zf.read(name), version)
                if rec is not None:
                    results.append(rec)
            except Exception as exc:
                print(f"[WARN] Failed {name}: {exc}", file=sys.stderr)
    return results


def build_database(zip_path: Path, db_path: Path, jsonl_path: Path, version: str, workers: int) -> None:
    t0 = time.time()
    print(f"Reading ZIP: {zip_path}", flush=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        html_entries = [
            n
            for n in zf.namelist()
            if n.endswith(".html") and ("/Manual/" in n or "/ScriptReference/" in n)
        ]
    html_entries.sort()
    print(f"Found {len(html_entries):,} HTML files in ZIP.", flush=True)

    # Split into batches for multiprocess parsing
    batch_size = 500
    batches = [
        (str(zip_path), html_entries[i : i + batch_size], version)
        for i in range(0, len(html_entries), batch_size)
    ]

    all_records: list[dict] = []
    done_files = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for batch_recs in ex.map(_worker_batch, batches):
            all_records.extend(batch_recs)
            done_files += batch_size
            if done_files % 5000 == 0 or done_files >= len(html_entries):
                print(
                    f"  Parsed ~{min(done_files, len(html_entries)):,}/{len(html_entries):,} "
                    f"-> kept {len(all_records):,} docs ({time.time() - t0:.1f}s)",
                    flush=True,
                )

    # Propagate namespace & implemented_in from parent class pages to member pages
    parent_meta: dict[str, tuple[str, str]] = {}
    for rec in all_records:
        if rec["section"] == "api" and rec["member_name"] == "" and rec["namespace"]:
            parent_meta[rec["slug"]] = (rec["namespace"], rec["implemented_in"])

    for rec in all_records:
        if rec["section"] == "api" and not rec["namespace"] and rec["parent_slug"] in parent_meta:
            ns, imp = parent_meta[rec["parent_slug"]]
            rec["namespace"] = ns
            if not rec["implemented_in"]:
                rec["implemented_in"] = imp

    # Write SQLite DB atomically
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = db_path.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    print(f"Writing SQLite FTS5 DB: {db_path}", flush=True)
    conn = sqlite3.connect(str(tmp_db))
    conn.execute("PRAGMA journal_mode = OFF;")
    conn.execute("PRAGMA synchronous = OFF;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.executescript(
        """
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version TEXT NOT NULL,
            section TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            parent_slug TEXT NOT NULL,
            title TEXT NOT NULL,
            namespace TEXT NOT NULL,
            class_name TEXT NOT NULL,
            member_name TEXT NOT NULL,
            inherits TEXT NOT NULL,
            implemented_in TEXT NOT NULL,
            breadcrumbs TEXT NOT NULL,
            url TEXT NOT NULL,
            summary TEXT NOT NULL,
            markdown TEXT NOT NULL,
            char_count INTEGER NOT NULL
        );

        CREATE INDEX idx_docs_section_class ON docs(section, class_name);
        CREATE INDEX idx_docs_parent_slug ON docs(parent_slug);
        CREATE INDEX idx_docs_namespace ON docs(namespace);
        CREATE INDEX idx_docs_title ON docs(title);

        CREATE VIRTUAL TABLE docs_fts USING fts5(
            slug,
            title,
            namespace,
            class_name,
            member_name,
            breadcrumbs,
            markdown,
            content='docs',
            content_rowid='id',
            tokenize="unicode61 tokenchars '_'"
        );
        """
    )

    conn.executemany(
        """
        INSERT OR REPLACE INTO docs (
            version, section, slug, parent_slug, title, namespace, class_name,
            member_name, inherits, implemented_in, breadcrumbs, url, summary,
            markdown, char_count
        ) VALUES (
            :version, :section, :slug, :parent_slug, :title, :namespace, :class_name,
            :member_name, :inherits, :implemented_in, :breadcrumbs, :url, :summary,
            :markdown, :char_count
        )
        """,
        all_records,
    )

    print("Building FTS5 full-text index...", flush=True)
    conn.execute("INSERT INTO docs_fts(docs_fts) VALUES('rebuild');")
    conn.execute("INSERT INTO docs_fts(docs_fts) VALUES('optimize');")

    manual_cnt = sum(1 for r in all_records if r["section"] == "manual")
    api_cnt = sum(1 for r in all_records if r["section"] == "api")
    unique_classes = len({r["parent_slug"] for r in all_records if r["section"] == "api"})
    total_chars = sum(r["char_count"] for r in all_records)

    meta_rows = [
        ("version", version),
        ("total_docs", str(len(all_records))),
        ("manual_docs", str(manual_cnt)),
        ("api_docs", str(api_cnt)),
        ("api_parent_classes", str(unique_classes)),
        ("total_chars", str(total_chars)),
        ("built_at", time.strftime("%Y-%m-%dT%H:%M:%S")),
    ]
    conn.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", meta_rows)
    conn.commit()
    conn.close()

    os.replace(tmp_db, db_path)

    # Write JSONL corpus for Gemma 4 training & external tooling
    print(f"Writing JSONL corpus: {jsonl_path}", flush=True)
    tmp_jsonl = jsonl_path.with_suffix(".jsonl.tmp")
    with tmp_jsonl.open("w", encoding="utf-8") as f:
        for rec in all_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp_jsonl, jsonl_path)

    elapsed = time.time() - t0
    print(
        f"\nDONE in {elapsed:.1f}s!\n"
        f"  Total docs : {len(all_records):,} (Manual: {manual_cnt:,}, API: {api_cnt:,})\n"
        f"  API classes: {unique_classes:,}\n"
        f"  Total chars: {total_chars:,} ({total_chars / (1024*1024):.1f} MB text)\n"
        f"  SQLite DB  : {db_path} ({db_path.stat().st_size / (1024*1024):.1f} MB)\n"
        f"  JSONL file : {jsonl_path} ({jsonl_path.stat().st_size / (1024*1024):.1f} MB)",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Unity Docs SQLite FTS5 DB from UnityDocumentation.zip")
    parser.add_argument(
        "--zip",
        type=Path,
        default=Path(r"E:\LocalStudyAI\work\unity_docs\6000.3\UnityDocumentation.zip"),
    )
    parser.add_argument("--version", default="6000.3")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(r"E:\LocalStudyAI\index\unity_docs\unity_docs_6000.3.db"),
    )
    parser.add_argument(
        "--jsonl",
        type=Path,
        default=Path(r"E:\LocalStudyAI\index\unity_docs\unity_docs_6000.3.jsonl"),
    )
    parser.add_argument("--workers", type=int, default=max(2, min(8, (os.cpu_count() or 4))))
    args = parser.parse_args()
    build_database(args.zip, args.db, args.jsonl, args.version, args.workers)


if __name__ == "__main__":
    main()
