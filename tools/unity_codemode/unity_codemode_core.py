"""Core engine for Unity 6000.3 Local Docs + C# Code Mode Editor Control.

Combines:
  1. Sub-10ms SQLite FTS5 search over all 39,103 official Unity 6000.3 docs
  2. Multilingual (Korean/English) semantic vector search via LocalStudyAI's isolated worker
  3. Live Unity Editor discovery, console inspection, C# Code Mode execution (script eval/run),
     and workflow actions via official Unity CLI 1.3+ (com.unity.pipeline)
  4. Automatic JSONL trajectory logging for Phase 3 Gemma 4 fine-tuning
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOCALSTUDY_ROOT = Path(os.environ.get("LOCALSTUDY_ROOT", r"E:\LocalStudyAI")).resolve()
STUDIO_APP_DIR = LOCALSTUDY_ROOT / "LocalStudyAI_Studio"
DEFAULT_DOCS_DB = Path(
    os.environ.get(
        "UNITY_DOCS_DB",
        str(LOCALSTUDY_ROOT / "index" / "unity_docs" / "unity_docs_6000.3.db"),
    )
).resolve()
TRACE_DIR = Path(
    os.environ.get(
        "UNITY_CODEMODE_TRACE_DIR",
        str(LOCALSTUDY_ROOT / "work" / "unity_agent_traces"),
    )
).resolve()
DEFAULT_PROJECTS_DIR = Path(os.environ.get("UNITY_PROJECTS_DIR", r"E:\Unity Projects"))

FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_가-힣]+")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_\-]")


def resolve_unity_cli() -> str:
    """Locate unity CLI executable reliably across PATH and standard Windows install path."""
    env_cli = os.environ.get("UNITY_CLI_PATH", "").strip()
    if env_cli and Path(env_cli).is_file():
        return env_cli
    found = shutil.which("unity")
    if found:
        return found
    win_default = Path.home() / "AppData" / "Local" / "Unity" / "bin" / "unity.exe"
    if win_default.is_file():
        return str(win_default)
    raise FileNotFoundError(
        "unity CLI를 찾을 수 없습니다. PowerShell에서 `irm https://unity.com/install.ps1 | iex` 로 설치하세요."
    )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_trace(record: dict[str, Any]) -> None:
    """Append structured execution trace for future Gemma 4 fine-tuning datasets."""
    try:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        trace_file = TRACE_DIR / "codemode_traces.jsonl"
        payload = {"timestamp": _now_iso(), **record}
        with trace_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except OSError:
        pass


# =============================================================================
# 1. Local Unity 6000.3 Docs (SQLite FTS5 + Symbol Lookup)
# =============================================================================

def _connect_docs_db(db_path: Path = DEFAULT_DOCS_DB) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"Unity 문서 DB를 찾을 수 없습니다: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _sanitize_fts_query(raw: str, operator: str = "AND") -> str:
    tokens = FTS_TOKEN_RE.findall(raw)
    if not tokens:
        return ""
    # Deduplicate preserving order
    seen: set[str] = set()
    uniq = []
    for t in tokens:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            uniq.append(t)
    return f" {operator} ".join(f'"{t}"' for t in uniq[:12])


def docs_search(
    query: str,
    *,
    section: str = "all",
    limit: int = 8,
    db_path: Path = DEFAULT_DOCS_DB,
) -> dict[str, Any]:
    """BM25 full-text search across all 39,103 official Unity 6000.3 docs."""
    q = (query or "").strip()
    if not q:
        raise ValueError("query를 비워둘 수 없습니다.")
    limit = max(1, min(30, int(limit)))
    if section not in ("all", "manual", "api"):
        raise ValueError("section은 'all', 'manual', 'api' 중 하나여야 합니다.")

    t0 = time.perf_counter()
    conn = _connect_docs_db(db_path)
    try:
        base_sql = """
            SELECT d.slug, d.section, d.title, d.namespace, d.class_name, d.member_name,
                   d.breadcrumbs, d.url, d.summary, bm25(docs_fts) AS rank
            FROM docs_fts
            JOIN docs d ON docs_fts.rowid = d.id
            WHERE docs_fts MATCH ?
        """
        sec_clause = " AND d.section = ?" if section in ("manual", "api") else ""
        order_clause = " ORDER BY rank LIMIT ?"

        def _run(fts_expr: str) -> list[dict[str, Any]]:
            if not fts_expr:
                return []
            params: list[Any] = [fts_expr]
            if sec_clause:
                params.append(section)
            params.append(limit)
            return [dict(r) for r in conn.execute(base_sql + sec_clause + order_clause, params).fetchall()]

        rows: list[dict[str, Any]] = []
        used_expr = q
        try:
            rows = _run(q)
        except sqlite3.OperationalError:
            rows = []

        if not rows:
            and_expr = _sanitize_fts_query(q, "AND")
            if and_expr and and_expr != q:
                used_expr = and_expr
                rows = _run(and_expr)

        if not rows:
            or_expr = _sanitize_fts_query(q, "OR")
            if or_expr:
                used_expr = or_expr
                rows = _run(or_expr)

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "query": q,
            "fts_expr": used_expr,
            "section": section,
            "count": len(rows),
            "elapsed_ms": elapsed_ms,
            "results": rows,
        }
    finally:
        conn.close()


def docs_get(
    slug_or_symbol: str,
    *,
    max_chars: int = 12000,
    db_path: Path = DEFAULT_DOCS_DB,
) -> dict[str, Any]:
    """Fetch full clean Markdown (and C# examples) by exact slug or Unity symbol."""
    target = (slug_or_symbol or "").strip()
    if not target:
        raise ValueError("slug_or_symbol을 지정하세요.")
    max_chars = max(500, min(60000, int(max_chars)))

    conn = _connect_docs_db(db_path)
    try:
        candidates = [
            target,
            f"ScriptReference/{target}",
            f"Manual/{target}",
            f"ScriptReference/{target.replace('.', '-')}",
        ]
        row = None
        for cand in candidates:
            row = conn.execute(
                "SELECT * FROM docs WHERE slug = ? OR title = ? COLLATE NOCASE LIMIT 1",
                (cand, target),
            ).fetchone()
            if row is not None:
                break

        if row is None and "." in target:
            # Try matching class_name + member_name (e.g. UnityEngine.Rigidbody.AddForce or Rigidbody.mass)
            parts = target.split(".")
            cls_guess, mem_guess = parts[-2], parts[-1]
            row = conn.execute(
                """
                SELECT * FROM docs
                WHERE section='api' AND class_name = ? COLLATE NOCASE AND member_name = ? COLLATE NOCASE
                LIMIT 1
                """,
                (cls_guess, mem_guess),
            ).fetchone()

        if row is None:
            fallback = docs_search(target, limit=5, db_path=db_path)
            return {
                "found": False,
                "target": target,
                "message": f"정확히 일치하는 문서를 찾지 못했습니다: {target}",
                "suggestions": [
                    {"slug": r["slug"], "title": r["title"], "section": r["section"]}
                    for r in fallback["results"]
                ],
            }

        item = dict(row)
        md = item.get("markdown", "")
        truncated = len(md) > max_chars
        if truncated:
            md = md[:max_chars] + f"\n\n... [truncated {len(item['markdown']) - max_chars:,} chars]"
        item["markdown"] = md
        item["truncated"] = truncated
        item["found"] = True
        return item
    finally:
        conn.close()


def docs_class_members(
    class_name: str,
    *,
    filter_text: str = "",
    limit: int = 60,
    db_path: Path = DEFAULT_DOCS_DB,
) -> dict[str, Any]:
    """List overview + properties/methods/events of a Unity Scripting API class."""
    cls = (class_name or "").strip()
    if not cls:
        raise ValueError("class_name을 지정하세요.")
    limit = max(1, min(200, int(limit)))

    conn = _connect_docs_db(db_path)
    try:
        params: list[Any] = [cls, f"ScriptReference/{cls}"]
        extra = ""
        if filter_text.strip():
            extra = " AND (member_name LIKE ? OR summary LIKE ? OR title LIKE ?)"
            pat = f"%{filter_text.strip()}%"
            params.extend([pat, pat, pat])
        params.append(limit)
        rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT slug, title, namespace, class_name, member_name, inherits, implemented_in, url, summary
                FROM docs
                WHERE section='api' AND (class_name = ? COLLATE NOCASE OR parent_slug = ? COLLATE NOCASE)
                {extra}
                ORDER BY CASE WHEN member_name='' THEN 0 ELSE 1 END, member_name
                LIMIT ?
                """,
                params,
            ).fetchall()
        ]
        return {
            "class_name": cls,
            "filter": filter_text,
            "count": len(rows),
            "members": rows,
        }
    finally:
        conn.close()


# =============================================================================
# 2. LocalStudyAI Multilingual Semantic Vector Search (Isolated CPU Worker)
# =============================================================================

def semantic_search_localstudyai(
    query: str,
    *,
    count: int = 6,
    unity_only: bool = True,
) -> dict[str, Any]:
    """Run Korean/English semantic vector search via LocalStudyAI's isolated search worker."""
    q = (query or "").strip()
    if not q:
        raise ValueError("query를 입력하세요.")
    count = max(1, min(15, int(count)))

    worker = STUDIO_APP_DIR / "localstudyai_search_worker.py"
    if not worker.is_file():
        raise FileNotFoundError(f"LocalStudyAI 검색 워커를 찾을 수 없습니다: {worker}")

    # Ask for more candidates if filtering strictly to Unity docs
    fetch_k = min(30, count * 3) if unity_only else count
    kinds = ["text_document"] if unity_only else [
        "text_document", "source_code", "pdf_text", "transcript"
    ]
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "LOCALSTUDY_ROOT": str(LOCALSTUDY_ROOT),
        "LOCALSTUDY_APP_DIR": str(STUDIO_APP_DIR),
        "HF_HOME": str(LOCALSTUDY_ROOT / "models" / "huggingface"),
        "HF_HUB_CACHE": str(LOCALSTUDY_ROOT / "models" / "huggingface" / "hub"),
        "TORCH_HOME": str(LOCALSTUDY_ROOT / "models" / "torch"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(worker)],
        input=json.dumps({"question": q, "kinds": kinds, "count": fetch_k}, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=90,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"LocalStudyAI semantic search 실패: {proc.stderr.strip()[:600]}")

    hits = json.loads(proc.stdout)
    if unity_only:
        hits = [h for h in hits if str(h.get("file", "")).replace("\\", "/").startswith("documents/unity_docs/")][:count]
    else:
        hits = hits[:count]

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "query": q,
        "unity_only": unity_only,
        "count": len(hits),
        "elapsed_ms": elapsed_ms,
        "results": hits,
    }


# =============================================================================
# 3. Unity CLI 1.3+ Runner & Editor Discovery
# =============================================================================

def run_unity_cli(
    args: list[str],
    *,
    cwd: str | Path | None = None,
    timeout: int = 60,
    expect_json: bool = True,
) -> dict[str, Any]:
    """Run unity CLI safely with no interactive prompts and structured JSON parsing."""
    cli = resolve_unity_cli()
    cmd = [cli, *args, "--non-interactive", "--no-banner"]
    if expect_json and "--format" not in args and "--json" not in args:
        cmd.extend(["--format", "json"])

    env = {
        **os.environ,
        "UNITY_NON_INTERACTIVE": "1",
        "UNITY_NO_BANNER": "1",
        "PYTHONUTF8": "1",
    }
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "exit_code": -1,
            "timed_out": True,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "command": cmd,
            "error": f"Unity CLI 명령이 {timeout}초 후 시간 초과되었습니다. 모달 다이얼로그 또는 도메인 리로드 중일 수 있습니다.",
        }

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()

    parsed = None
    if expect_json and stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            # Sometimes warnings precede JSON; try locating first '{'
            brace = stdout.find("{")
            if brace >= 0:
                try:
                    parsed = json.loads(stdout[brace:])
                except json.JSONDecodeError:
                    parsed = None

    return {
        "ok": proc.returncode == 0 and (parsed.get("success", True) if isinstance(parsed, dict) else True),
        "exit_code": proc.returncode,
        "elapsed_ms": elapsed_ms,
        "command": cmd,
        "envelope": parsed,
        "stdout": "" if parsed is not None else stdout[:6000],
        "stderr": stderr[:3000],
    }


def _discover_local_projects() -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    if not DEFAULT_PROJECTS_DIR.is_dir():
        return projects
    for child in sorted(DEFAULT_PROJECTS_DIR.iterdir()):
        if not child.is_dir():
            continue
        ver_file = child / "ProjectSettings" / "ProjectVersion.txt"
        if not ver_file.is_file():
            continue
        version = ""
        try:
            for line in ver_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("m_EditorVersion:"):
                    version = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
        manifest_file = child / "Packages" / "manifest.json"
        has_pipeline = False
        if manifest_file.is_file():
            try:
                has_pipeline = "com.unity.pipeline" in manifest_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                pass
        projects.append({
            "name": child.name,
            "path": str(child),
            "editor_version": version,
            "has_pipeline_package": has_pipeline,
        })
    return projects


def _resolve_target_project(project_path: str = "") -> tuple[str | None, list[dict[str, Any]]]:
    """Return resolved connected project path (or explicit path) plus list of live instances."""
    status = run_unity_cli(["status"], timeout=15)
    instances: list[dict[str, Any]] = []
    env = status.get("envelope")
    if isinstance(env, dict):
        data = env.get("data") or {}
        instances = data.get("items") or data.get("instances") or []

    explicit = (project_path or os.environ.get("UNITY_PROJECT_PATH", "")).strip()
    if explicit:
        return explicit, instances
    if len(instances) == 1:
        p = instances[0].get("projectPath") or instances[0].get("project")
        if p:
            return str(p), instances
    return None, instances


def editor_status(project_path: str = "") -> dict[str, Any]:
    """Check running Unity Editors, Safe Mode, console status, and local project readiness."""
    status_res = run_unity_cli(["status"], timeout=15)
    env = status_res.get("envelope") or {}
    data = env.get("data") if isinstance(env, dict) else {}
    instances = (data or {}).get("items") or (data or {}).get("instances") or []
    local_projects = _discover_local_projects()

    result: dict[str, Any] = {
        "connected": len(instances) > 0,
        "instance_count": len(instances),
        "instances": instances,
        "local_projects": local_projects,
        "errors": env.get("errors", []) if isinstance(env, dict) else [],
        "notifications": env.get("notifications", []) if isinstance(env, dict) else [],
    }

    target, _ = _resolve_target_project(project_path)
    if target and instances:
        ed = run_unity_cli(
            ["command", "editor", "status", "--project-path", target, "--caller", "plugin", "--skill", "unity-pipeline"],
            timeout=10,
        )
        cs = run_unity_cli(
            ["command", "console", "status", "--project-path", target, "--caller", "plugin", "--skill", "unity-pipeline"],
            timeout=10,
        )
        result["target_project"] = target
        result["editor_detail"] = (ed.get("envelope") or {}).get("data") if isinstance(ed.get("envelope"), dict) else ed
        result["console_status"] = (cs.get("envelope") or {}).get("data") if isinstance(cs.get("envelope"), dict) else cs
    elif not instances:
        result["setup_hint"] = (
            "연결된 Unity Editor가 없습니다. Unity 프로젝트에 Pipeline 패키지를 설치(`unity pipeline install --project-path \"<프로젝트경로>\"`)하고 "
            "Unity Editor에서 해당 프로젝트를 열어주세요."
        )
    return result


def commands_discover(query: str = "", project_path: str = "") -> dict[str, Any]:
    """Search live Editor Pipeline commands and Unity CLI commands on demand."""
    q = (query or "").strip()
    args = ["command"]
    if q:
        args.extend(["--query", q])
    if project_path.strip():
        args.extend(["--project-path", project_path.strip()])
    res = run_unity_cli(args, timeout=15)
    return {
        "ok": res["ok"],
        "exit_code": res["exit_code"],
        "query": q,
        "data": (res.get("envelope") or {}).get("data") if isinstance(res.get("envelope"), dict) else res.get("stdout"),
        "errors": (res.get("envelope") or {}).get("errors", []) if isinstance(res.get("envelope"), dict) else [],
    }


def console_read(
    project_path: str = "",
    *,
    level: str = "error",
    since: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    """Read Unity Editor console status and recent entries (never clears user console)."""
    target, instances = _resolve_target_project(project_path)
    if not instances:
        return {
            "ok": False,
            "error": "실행 중인 Unity Pipeline 에디터가 없습니다. 먼저 unity_editor_status를 확인하세요.",
        }
    base_flags = ["--caller", "plugin", "--skill", "unity-pipeline"]
    if target:
        base_flags.extend(["--project-path", target])

    status_res = run_unity_cli(["command", "console", "status", *base_flags], timeout=15)
    get_args = ["command", "console", "get", *base_flags, "--"]
    if level and level != "all":
        get_args.extend(["--level", level])
    if since:
        get_args.extend(["--since", since])
    if limit:
        get_args.extend(["--limit", str(max(1, min(200, int(limit))))])
    entries_res = run_unity_cli(get_args, timeout=15)

    return {
        "ok": status_res["ok"] and entries_res["ok"],
        "target_project": target,
        "status": (status_res.get("envelope") or {}).get("data") if isinstance(status_res.get("envelope"), dict) else status_res,
        "entries": (entries_res.get("envelope") or {}).get("data") if isinstance(entries_res.get("envelope"), dict) else entries_res,
    }


# =============================================================================
# 4. True Unity C# Code Mode (Zero Domain-Reload Script Execution)
# =============================================================================

def csharp_codemode(
    code: str,
    *,
    project_path: str = "",
    mode: str = "eval",
    entry: str = "",
    args_json: str = "",
    dry_run: bool = False,
    auto_import: bool = True,
    timeout: int = 60,
    save_name: str = "",
) -> dict[str, Any]:
    """Write C# outside Assets/ and compile/run in-memory inside the live Unity Editor.

    mode='eval': Top-level C# script (`using`, statements, `await Wait.Until(...)`, `return x;`)
    mode='run' : Named static entry point (`public static class Builder { public static object Run() { ... } }`)
    """
    src = (code or "").strip()
    if not src:
        raise ValueError("실행할 C# code가 비어 있습니다.")
    if mode not in ("eval", "run"):
        raise ValueError("mode는 'eval' 또는 'run'이어야 합니다.")
    if mode == "run" and not entry.strip():
        raise ValueError("mode='run'일 때는 --entry (예: 'Builder.Run')를 지정해야 합니다.")

    target, instances = _resolve_target_project(project_path)
    if not target:
        return {
            "ok": False,
            "error": (
                "대상 Unity 프로젝트 경로를 결정할 수 없습니다. "
                "Unity Editor를 열거나 project_path를 명시하세요."
            ),
            "instances": instances,
        }

    proj_dir = Path(target).resolve()
    if not proj_dir.is_dir():
        return {"ok": False, "error": f"프로젝트 디렉토리가 존재하지 않습니다: {proj_dir}"}

    # Always write OUTSIDE Assets/ to avoid triggering asset import & 15-20s domain reload!
    script_dir = proj_dir / "AgentScripts" / "_codemode"
    script_dir.mkdir(parents=True, exist_ok=True)

    code_hash = hashlib.sha1(src.encode("utf-8")).hexdigest()[:10]
    if save_name.strip():
        clean_name = SAFE_NAME_RE.sub("_", save_name.strip())[:60]
        filename = f"{clean_name}.cs"
    else:
        filename = f"cm_{mode}_{code_hash}.cs"
    script_path = script_dir / filename
    script_path.write_text(src + "\n", encoding="utf-8")
    rel_script = f"AgentScripts/_codemode/{filename}"

    if not instances:
        res = {
            "ok": False,
            "connected": False,
            "script_path": str(script_path),
            "relative_script_path": rel_script,
            "error": (
                "C# Code Mode 스크립트를 저장했지만 실행 중인 Unity Pipeline 에디터가 연결되어 있지 않습니다. "
                f"`unity pipeline install --project-path \"{proj_dir}\"` 후 에디터를 열어 실행하세요."
            ),
        }
        _append_trace({"tool": "unity_csharp_codemode", "mode": mode, "dry_run": dry_run, "code": src, "result": res})
        return res

    # Save console cursor before execution so we only report NEW errors caused by this run
    base_flags = ["--caller", "plugin", "--skill", "unity-pipeline", "--project-path", str(proj_dir)]
    pre_console = run_unity_cli(["command", "console", "status", *base_flags], timeout=10)
    cursor = ""
    if isinstance(pre_console.get("envelope"), dict):
        cdata = pre_console["envelope"].get("data") or {}
        cursor = str(cdata.get("cursor") or cdata.get("nextCursor") or "")

    # Build Unity Pipeline command
    if mode == "eval":
        cmd_args = ["command", "script", "eval", *base_flags, "--file", rel_script]
        if dry_run:
            cmd_args.append("--dry-run")
        if auto_import:
            cmd_args.append("--auto-import")
    else:
        cmd_args = ["command", "script", "run", *base_flags, "--file", rel_script, "--entry", entry.strip()]
        if args_json.strip():
            cmd_args.extend(["--args", args_json.strip()])
        if dry_run:
            cmd_args.extend(["--dry-run", "true"])

    exec_res = run_unity_cli(cmd_args, cwd=proj_dir, timeout=max(10, min(300, int(timeout))))

    # Read new console errors after execution
    post_errors: list[Any] = []
    if cursor:
        err_res = run_unity_cli(
            ["command", "console", "get", *base_flags, "--", "--since", cursor, "--level", "error"],
            timeout=10,
        )
        if isinstance(err_res.get("envelope"), dict):
            edata = err_res["envelope"].get("data")
            if isinstance(edata, dict):
                post_errors = edata.get("entries") or edata.get("items") or []
            elif isinstance(edata, list):
                post_errors = edata

    env = exec_res.get("envelope") if isinstance(exec_res.get("envelope"), dict) else None
    out: dict[str, Any] = {
        "ok": exec_res["ok"],
        "exit_code": exec_res["exit_code"],
        "mode": mode,
        "dry_run": dry_run,
        "script_path": str(script_path),
        "relative_script_path": rel_script,
        "elapsed_ms": exec_res["elapsed_ms"],
        "data": env.get("data") if env else exec_res.get("stdout"),
        "errors": env.get("errors", []) if env else ([exec_res.get("stderr")] if exec_res.get("stderr") else []),
        "new_console_errors": post_errors,
    }
    _append_trace({
        "tool": "unity_csharp_codemode",
        "project": str(proj_dir),
        "mode": mode,
        "entry": entry,
        "dry_run": dry_run,
        "code": src,
        "ok": out["ok"],
        "errors": out["errors"],
        "new_console_errors": post_errors,
        "elapsed_ms": out["elapsed_ms"],
    })
    return out


# =============================================================================
# 5. Unity Workflow Actions (Recompile, PlayMode, Tests, Capture, MethodReload)
# =============================================================================

def workflow_action(
    action: str,
    *,
    project_path: str = "",
    params_json: str = "{}",
) -> dict[str, Any]:
    """High-level lifecycle dispatcher for Unity Editor verification & control."""
    valid = {
        "recompile",
        "playmode_start",
        "playmode_stop",
        "playmode_pause",
        "test_list",
        "test_run",
        "capture_game",
        "capture_scene",
        "auto_tick_on",
        "auto_tick_off",
        "method_reload",
        "raw_command",
    }
    if action not in valid:
        raise ValueError(f"지원하지 않는 action입니다: {action}. 가능: {sorted(valid)}")

    params = json.loads(params_json) if params_json.strip() else {}
    if not isinstance(params, dict):
        raise ValueError("params_json은 JSON 객체여야 합니다.")

    target, instances = _resolve_target_project(project_path)
    if not instances:
        return {"ok": False, "action": action, "error": "연결된 Unity Pipeline 에디터가 없습니다."}

    base_flags = ["--caller", "plugin", "--skill", "unity-pipeline"]
    if target:
        base_flags.extend(["--project-path", target])

    if action == "recompile":
        # Trigger domain reload and poll recompile_status safely
        trigger = run_unity_cli(["command", "script", "recompile", *base_flags], timeout=30)
        deadline = time.time() + int(params.get("timeout", 90))
        last_status = trigger
        while time.time() < deadline:
            time.sleep(1.5)
            st = run_unity_cli(["command", "script", "recompile_status", *base_flags], timeout=15)
            last_status = st
            env = st.get("envelope") if isinstance(st.get("envelope"), dict) else {}
            data = env.get("data") if isinstance(env, dict) else {}
            state = str((data or {}).get("status") or (data or {}).get("state") or "").lower()
            if state in ("completed", "up_to_date", "failed", "error"):
                break
        return {"ok": last_status["ok"], "action": action, "result": last_status.get("envelope") or last_status}

    if action == "playmode_start":
        res = run_unity_cli(["command", "editor.playmode", "start", *base_flags], timeout=30)
    elif action == "playmode_stop":
        res = run_unity_cli(["command", "editor.playmode", "stop", *base_flags], timeout=30)
    elif action == "playmode_pause":
        res = run_unity_cli(["command", "editor.playmode", "pause", *base_flags], timeout=15)
    elif action == "auto_tick_on":
        res = run_unity_cli(["command", "editor", "set_auto_tick", "--enabled", "true", *base_flags], timeout=15)
    elif action == "auto_tick_off":
        res = run_unity_cli(["command", "editor", "set_auto_tick", "--enabled", "false", *base_flags], timeout=15)
    elif action == "test_list":
        mode = str(params.get("mode", "editor"))
        res = run_unity_cli(["command", "test", "list", "--mode", mode, *base_flags], timeout=30)
    elif action == "test_run":
        mode = str(params.get("mode", "editor"))
        args = ["command", "test", "run", "--mode", mode, *base_flags]
        if params.get("filter"):
            args.extend(["--filter", str(params["filter"])])
        res = run_unity_cli(args, timeout=int(params.get("timeout", 120)))
    elif action in ("capture_game", "capture_scene"):
        view = "game_view" if action == "capture_game" else "scene_view"
        out_path = str(params.get("output_path", f"AgentScripts/Screenshots/{view}_{int(time.time())}.png"))
        args = ["command", "capture", view, "--output-path", out_path, *base_flags]
        if params.get("max_resolution"):
            args.extend(["--max-resolution", str(params["max_resolution"])])
        res = run_unity_cli(args, timeout=30)
    elif action == "method_reload":
        filename = str(params.get("filename", "")).strip()
        if not filename:
            raise ValueError("method_reload에는 params_json에 'filename'이 필요합니다 (예: Assets/Spinner.cs).")
        res = run_unity_cli(["command", "script.methodreload", "reload", "--filename", filename, *base_flags], timeout=60)
    elif action == "raw_command":
        cmd_parts = params.get("command")
        if isinstance(cmd_parts, str):
            cmd_parts = cmd_parts.split()
        if not isinstance(cmd_parts, list) or not cmd_parts:
            raise ValueError("raw_command에는 params_json.command (예: ['scene', 'get_hierarchy'])가 필요합니다.")
        if any(str(p).lower() == "clear" for p in cmd_parts) and any(str(p).lower() == "console" for p in cmd_parts):
            raise ValueError("안전 규칙상 `console clear`는 허용되지 않습니다.")
        extra = [str(x) for x in (params.get("args") or [])]
        res = run_unity_cli(["command", *[str(p) for p in cmd_parts], *extra, *base_flags], timeout=int(params.get("timeout", 60)))
    else:
        raise ValueError(f"Unhandled action: {action}")

    _append_trace({"tool": "unity_workflow_action", "action": action, "params": params, "ok": res["ok"]})
    return {
        "ok": res["ok"],
        "exit_code": res["exit_code"],
        "action": action,
        "elapsed_ms": res["elapsed_ms"],
        "result": res.get("envelope") or res.get("stdout") or res.get("stderr"),
    }
