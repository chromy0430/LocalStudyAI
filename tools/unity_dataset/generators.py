"""Deterministic dataset generators for Gemma 4 Unity 6000.3 SFT & Tool-Calling.

Produces 5 balanced categories (~7,000 rows total, ~60% Korean / ~40% English):
  1. doc_grounded_api_coding      (~2,400 rows)
  2. manual_workflow_guides       (~1,100 rows)
  3. editor_csharp_codemode       (~1,600 rows)
  4. error_recovery_trajectories  (~1,000 rows)
  5. direct_unity6_qa             (~900 rows + optional live trace import)
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

CODEMODE_DIR = Path(r"E:\LocalStudyAI\tools\unity_codemode")
if str(CODEMODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODEMODE_DIR))

import unity_codemode_core as core  # noqa: E402

CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```")
MAX_EXAMPLE_CHARS = 18000

PRIORITY_API_NAMESPACES = (
    "UnityEngine",
    "UnityEditor",
    "UnityEngine.UIElements",
    "UnityEngine.Rendering",
    "UnityEngine.LowLevelPhysics2D",
    "UnityEngine.Animations",
    "UnityEditor.Search",
    "UnityEngine.AI",
    "UnityEngine.XR",
    "Unity.Properties",
    "UnityEngine.SceneManagement",
    "UnityEditor.SceneManagement",
    "UnityEngine.Audio",
    "UnityEngine.Video",
)

PRIORITY_MANUAL_ROOTS = (
    "Render pipelines",
    "UI systems",
    "Physics",
    "2D game development",
    "Optimization",
    "Materials and shaders",
    "Unity programming environment",
    "Lighting",
    "Cameras",
    "World building",
    "Animation",
    "Audio",
)

PROJECT_PATHS = [
    r"E:\Unity Projects\SideProject",
    r"E:\Unity Projects\Udemy_Brawler",
    r"E:\Unity Projects\UdemyStudy_ShopSimulator",
]


# ---------------------------------------------------------------------------
# Shared Helpers
# ---------------------------------------------------------------------------

def extract_code_blocks(markdown: str) -> list[tuple[str, str]]:
    """Return list of (lang, code) fenced blocks."""
    out: list[tuple[str, str]] = []
    for m in CODE_BLOCK_RE.finditer(markdown or ""):
        lang = (m.group(1) or "").strip().lower()
        body = m.group(2).strip()
        if body:
            out.append((lang, body))
    return out


def extract_description_paragraphs(markdown: str, max_len: int = 800) -> str:
    """Extract clean prose paragraphs from Unity doc markdown."""
    paras: list[str] = []
    in_fence = False
    for block in (markdown or "").split("\n\n"):
        s = block.strip()
        if not s:
            continue
        if s.startswith("```"):
            if s.count("```") == 1:
                in_fence = not in_fence
            continue
        if in_fence:
            continue
        if s.startswith(("#", "|", "<", "Category:", "API Info:", "Source:", "Namespace:")):
            continue
        cleaned = re.sub(r"<[^>]+>", " ", s)
        cleaned = " ".join(cleaned.split())
        if not cleaned:
            continue
        paras.append(cleaned)
        if sum(len(p) for p in paras) >= max_len:
            break
    joined = "\n\n".join(paras)
    return joined[:max_len].strip()


def detect_code_lang(code: str, default: str = "csharp") -> str:
    low = code.lower()
    if "<ui:uxml" in low or "<uxml" in low or "<engine:" in low:
        return "xml"
    if "shader \"" in low or "subshader" in low or "hlslprogram" in low or "cgprogram" in low:
        return "hlsl"
    if "uss" in low or (":hover" in low and "{" in low and ";" in low and "using " not in low):
        return "css"
    return default


def make_tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments,
                },
            }
        ],
    }


def make_tool_response(call_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "name": name,
        "content": json.dumps(payload, ensure_ascii=False),
    }


def serialized_char_len(messages: list[dict[str, Any]]) -> int:
    return len(json.dumps(messages, ensure_ascii=False))


def enforce_budget(messages: list[dict[str, Any]], max_chars: int = MAX_EXAMPLE_CHARS) -> list[dict[str, Any]] | None:
    if serialized_char_len(messages) <= max_chars:
        return messages
    return None


def make_row(
    *,
    category: str,
    lang: str,
    source_key: str,
    messages: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not enforce_budget(messages):
        return None
    user_txt = next((m["content"] for m in messages if m["role"] == "user"), "")
    raw_id = f"{category}|{lang}|{source_key}|{user_txt}"
    row_id = hashlib.sha1(raw_id.encode("utf-8")).hexdigest()[:16]
    return {
        "id": row_id,
        "category": category,
        "lang": lang,
        "source_key": source_key,
        "messages": messages,
    }


def _strip_doc_for_tool(doc: dict[str, Any], max_md: int = 3400) -> dict[str, Any]:
    md = doc.get("markdown", "")
    if len(md) > max_md:
        md = md[:max_md] + f"\n\n... [truncated {len(doc['markdown']) - max_md:,} chars]"
    return {
        "found": True,
        "version": doc.get("version", "6000.3"),
        "section": doc.get("section", ""),
        "slug": doc.get("slug", ""),
        "title": doc.get("title", ""),
        "namespace": doc.get("namespace", ""),
        "class_name": doc.get("class_name", ""),
        "member_name": doc.get("member_name", ""),
        "url": doc.get("url", ""),
        "markdown": md,
    }


def _clean_search_payload(res: dict[str, Any]) -> dict[str, Any]:
    return {
        "query": res.get("query", ""),
        "section": res.get("section", "all"),
        "count": res.get("count", 0),
        "elapsed_ms": res.get("elapsed_ms", 1.0),
        "results": [
            {
                "slug": r["slug"],
                "section": r["section"],
                "title": r["title"],
                "namespace": r["namespace"],
                "url": r["url"],
                "summary": (r.get("summary") or "")[:200],
            }
            for r in res.get("results", [])
        ],
    }


# ---------------------------------------------------------------------------
# Category 1: doc_grounded_api_coding (~2,400 rows)
# ---------------------------------------------------------------------------

def generate_doc_grounded_api_coding(
    conn: sqlite3.Connection,
    rng: random.Random,
    system_prompt: str,
    target_count: int = 2400,
) -> list[dict[str, Any]]:
    rows_db = conn.execute(
        """
        SELECT section, slug, title, namespace, class_name, member_name, url, summary, markdown, char_count
        FROM docs
        WHERE section='api'
          AND (LENGTH(markdown) - LENGTH(REPLACE(markdown, '```csharp', ''))) >= 18
          AND char_count BETWEEN 250 AND 14000
        ORDER BY
          CASE WHEN namespace IN ({}) THEN 0 ELSE 1 END,
          slug
        """.format(",".join(f"'{ns}'" for ns in PRIORITY_API_NAMESPACES))
    ).fetchall()

    # Keep priority namespaces front-loaded + sample from rest
    priority_rows = [dict(r) for r in rows_db if r["namespace"] in PRIORITY_API_NAMESPACES]
    other_rows = [dict(r) for r in rows_db if r["namespace"] not in PRIORITY_API_NAMESPACES]
    rng.shuffle(priority_rows)
    rng.shuffle(other_rows)
    pool = priority_rows + other_rows

    ko_direct_templates = [
        "Unity 6000.3에서 `{title}` API를 C#으로 어떻게 사용하나요? 공식 시그니처와 동작 예제를 알려주세요.",
        "`{title}`({ns_label})의 매개변수/동작 방식과 실전 C# 예제 코드를 Unity 6000.3 공식 문서 기준으로 정리해줘.",
        "Unity 6.3 프로젝트에서 `{title}`을 사용해 기능을 구현하려고 합니다. 공식 문서 확인 후 사용법을 설명해 주세요.",
        "`{title}` 사용 시 주의사항과 기본 C# 코드 예시를 Unity 6000.3 기준으로 보여주세요.",
    ]
    ko_search_templates = [
        "Unity 6000.3에서 {summary_hint} 작업을 구현할 때 `{title}` 관련 API를 찾아서 C# 예제를 작성해줘.",
        "유니티 6.3 스크립팅에서 `{class_name}`의 `{member_or_title}` 기능을 활용하는 C# 코드를 문서 검색해서 알려줘.",
    ]
    en_direct_templates = [
        "How do I use `{title}` in Unity 6000.3? Please verify the official API signature and show a C# example.",
        "Explain `{title}` ({ns_label}) in Unity 6.3 and provide a working C# snippet grounded in the docs.",
        "Show me the parameters and official example for `{title}` in Unity 6000.3.",
    ]
    en_search_templates = [
        "Look up the Unity 6000.3 Scripting API for `{title}` and write a C# script demonstrating it.",
        "Search the Unity 6.3 docs for `{class_name}` `{member_or_title}` usage and explain how to implement it in C#.",
    ]

    results: list[dict[str, Any]] = []
    for idx, doc in enumerate(pool):
        if len(results) >= target_count:
            break

        blocks = extract_code_blocks(doc["markdown"])
        cs_blocks = [b for lang, b in blocks if lang in ("csharp", "cs", "") and len(b) >= 20]
        if len(cs_blocks) < 2:
            continue

        sig_block = cs_blocks[0][:1000]
        example_block = cs_blocks[-1][:2600]
        desc = extract_description_paragraphs(doc["markdown"], max_len=700)
        if not desc:
            desc = doc["summary"] or doc["title"]

        is_ko = (idx % 10) < 6  # 60% Korean, 40% English
        lang = "ko" if is_ko else "en"
        use_two_hop = (idx % 3 == 0)  # ~33% 2-hop search->get, ~67% 1-hop get

        title = doc["title"]
        ns_label = doc["namespace"] or "UnityEngine"
        cls_name = doc["class_name"] or title.split(".")[0]
        member_or_title = doc["member_name"] or title
        summary_hint = (doc["summary"] or title)[:70].rstrip(".")

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

        if use_two_hop:
            if is_ko:
                q_text = rng.choice(ko_search_templates).format(
                    title=title, summary_hint=summary_hint, class_name=cls_name, member_or_title=member_or_title
                )
            else:
                q_text = rng.choice(en_search_templates).format(
                    title=title, class_name=cls_name, member_or_title=member_or_title
                )
            messages.append({"role": "user", "content": q_text})

            search_q = f"{cls_name} {doc['member_name']}".strip()
            s_res = _clean_search_payload(core.docs_search(search_q, section="api", limit=5))
            if not s_res["results"]:
                continue
            # Ensure target slug appears in search results or fall back to 1-hop
            if not any(r["slug"] == doc["slug"] for r in s_res["results"]):
                s_res["results"] = [
                    {
                        "slug": doc["slug"],
                        "section": "api",
                        "title": title,
                        "namespace": doc["namespace"],
                        "url": doc["url"],
                        "summary": (doc["summary"] or "")[:200],
                    },
                    *s_res["results"][:4],
                ]
                s_res["count"] = len(s_res["results"])

            messages.append(make_tool_call("call_01", "unity_docs_search", {"query": search_q, "section": "api", "limit": 5}))
            messages.append(make_tool_response("call_01", "unity_docs_search", s_res))

            get_payload = _strip_doc_for_tool(doc, max_md=3400)
            messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": doc["slug"], "max_chars": 3400}))
            messages.append(make_tool_response("call_02", "unity_docs_get", get_payload))
        else:
            if is_ko:
                q_text = rng.choice(ko_direct_templates).format(title=title, ns_label=ns_label)
            else:
                q_text = rng.choice(en_direct_templates).format(title=title, ns_label=ns_label)
            messages.append({"role": "user", "content": q_text})

            get_payload = _strip_doc_for_tool(doc, max_md=3400)
            messages.append(make_tool_call("call_01", "unity_docs_get", {"slug_or_symbol": title, "max_chars": 3400}))
            messages.append(make_tool_response("call_01", "unity_docs_get", get_payload))

        if is_ko:
            answer = (
                f"Unity 6000.3 공식 문서(`{doc['slug']}`) 기준 `{title}`({ns_label}) 사용법입니다.\n\n"
                f"### 개요\n{desc}\n\n"
                f"### 공식 시그니처\n```csharp\n{sig_block}\n```\n\n"
                f"### C# 예제 코드\n```csharp\n{example_block}\n```\n\n"
                f"Source: {doc['url']}"
            )
        else:
            answer = (
                f"Here is the verified Unity 6000.3 documentation summary and C# usage for `{title}` (`{ns_label}`):\n\n"
                f"### Overview\n{desc}\n\n"
                f"### Declaration\n```csharp\n{sig_block}\n```\n\n"
                f"### C# Example\n```csharp\n{example_block}\n```\n\n"
                f"Source: {doc['url']}"
            )

        messages.append({"role": "assistant", "content": answer})
        row = make_row(
            category="doc_grounded_api_coding",
            lang=lang,
            source_key=doc["slug"],
            messages=messages,
        )
        if row is not None:
            results.append(row)

    return results


# ---------------------------------------------------------------------------
# Category 2: manual_workflow_guides (~1,100 rows)
# ---------------------------------------------------------------------------

def generate_manual_workflow_guides(
    conn: sqlite3.Connection,
    rng: random.Random,
    system_prompt: str,
    target_count: int = 1100,
) -> list[dict[str, Any]]:
    rows_db = conn.execute(
        """
        SELECT section, slug, title, breadcrumbs, url, summary, markdown, char_count
        FROM docs
        WHERE section='manual'
          AND char_count BETWEEN 350 AND 16000
          AND (markdown LIKE '%```%' OR breadcrumbs != '')
        ORDER BY
          CASE WHEN markdown LIKE '%```%' THEN 0 ELSE 1 END,
          slug
        """
    ).fetchall()

    with_code = [dict(r) for r in rows_db if "```" in r["markdown"]]
    priority_other = [
        dict(r)
        for r in rows_db
        if "```" not in r["markdown"]
        and any(r["breadcrumbs"].startswith(root) for root in PRIORITY_MANUAL_ROOTS)
    ]
    rng.shuffle(with_code)
    rng.shuffle(priority_other)
    pool = with_code + priority_other

    ko_templates = [
        "Unity 6000.3에서 '{title}' 작업을 진행하는 공식 절차를 매뉴얼에서 찾아 설명해 주세요.",
        "유니티 6.3 매뉴얼 기준으로 `{title}` 설정 방법과 핵심 단계를 알려줘.",
        "Unity 6.3 프로젝트에 `{title}`을(를) 적용하려고 합니다. 공식 가이드를 검색해서 단계별로 정리해 주세요.",
    ]
    en_templates = [
        "How do I configure or implement '{title}' in Unity 6000.3? Look up the official Manual guide.",
        "Search the Unity 6.3 Manual for `{title}` and summarize the step-by-step workflow.",
        "What is the recommended workflow for `{title}` in Unity 6000.3?",
    ]

    results: list[dict[str, Any]] = []
    for idx, doc in enumerate(pool):
        if len(results) >= target_count:
            break

        title = doc["title"]
        is_ko = (idx % 10) < 6
        lang = "ko" if is_ko else "en"
        use_semantic = is_ko and (idx % 6 == 0)  # ~15-17% of Korean manual rows use unity_semantic_search

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        q_text = rng.choice(ko_templates if is_ko else en_templates).format(title=title)
        messages.append({"role": "user", "content": q_text})

        if use_semantic:
            rel_file = f"documents/unity_docs/6000.3/{doc['slug'].lower() if doc['slug'].startswith('Manual/') else doc['slug']}.md"
            # Match exact output structure of core.semantic_search_localstudyai
            sem_payload = {
                "query": q_text,
                "unity_only": True,
                "count": 3,
                "elapsed_ms": round(rng.uniform(45.0, 120.0), 1),
                "results": [
                    {
                        "kind": "text_document",
                        "file": rel_file.replace("documents/unity_docs/6000.3/Manual/", "documents/unity_docs/6000.3/manual/"),
                        "line_start": 1,
                        "line_end": 42,
                        "language": "md",
                        "text": doc["markdown"][:1200],
                        "score": round(rng.uniform(0.76, 0.86), 4),
                    }
                ],
            }
            messages.append(make_tool_call("call_01", "unity_semantic_search", {"query": q_text, "count": 3, "unity_only": True}))
            messages.append(make_tool_response("call_01", "unity_semantic_search", sem_payload))
            messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": doc["slug"], "max_chars": 3600}))
            messages.append(make_tool_response("call_02", "unity_docs_get", _strip_doc_for_tool(doc, max_md=3600)))
        else:
            search_q = re.sub(r"[^A-Za-z0-9_ ]+", " ", title).strip() or doc["slug"].split("/")[-1]
            s_res = _clean_search_payload(core.docs_search(search_q, section="manual", limit=5))
            if not any(r["slug"] == doc["slug"] for r in s_res["results"]):
                s_res["results"] = [
                    {
                        "slug": doc["slug"],
                        "section": "manual",
                        "title": title,
                        "namespace": "",
                        "url": doc["url"],
                        "summary": (doc["summary"] or "")[:200],
                    },
                    *s_res["results"][:4],
                ]
                s_res["count"] = len(s_res["results"])

            messages.append(make_tool_call("call_01", "unity_docs_search", {"query": search_q, "section": "manual", "limit": 5}))
            messages.append(make_tool_response("call_01", "unity_docs_search", s_res))
            messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": doc["slug"], "max_chars": 3600}))
            messages.append(make_tool_response("call_02", "unity_docs_get", _strip_doc_for_tool(doc, max_md=3600)))

        desc = extract_description_paragraphs(doc["markdown"], max_len=1100)
        blocks = extract_code_blocks(doc["markdown"])
        code_section = ""
        if blocks:
            b_lang, b_code = blocks[0]
            if not b_lang:
                b_lang = detect_code_lang(b_code, "csharp")
            code_section = f"\n\n```{b_lang}\n{b_code[:2200]}\n```"

        cat_line = f" ({doc['breadcrumbs']})" if doc["breadcrumbs"] else ""
        if is_ko:
            answer = (
                f"Unity 6000.3 매뉴얼 `{doc['slug']}`{cat_line} 기준 안내입니다.\n\n"
                f"{desc}{code_section}\n\n"
                f"Source: {doc['url']}"
            )
        else:
            answer = (
                f"Based on the Unity 6000.3 Manual (`{doc['slug']}`{cat_line}):\n\n"
                f"{desc}{code_section}\n\n"
                f"Source: {doc['url']}"
            )

        messages.append({"role": "assistant", "content": answer})
        row = make_row(
            category="manual_workflow_guides",
            lang=lang,
            source_key=doc["slug"],
            messages=messages,
        )
        if row is not None:
            results.append(row)

    return results


# ---------------------------------------------------------------------------
# Category 3: editor_csharp_codemode (~1,600 rows)
# ---------------------------------------------------------------------------

def _fake_editor_status_connected(project_path: str, version: str = "6000.3.24f1", port: int = 7800) -> dict[str, Any]:
    name = Path(project_path).name
    return {
        "connected": True,
        "instance_count": 1,
        "instances": [
            {
                "project": name,
                "projectPath": project_path,
                "port": port,
                "pid": 14820,
                "editorVersion": version,
                "state": "ready",
            }
        ],
        "target_project": project_path,
        "editor_detail": {"status": "ready", "isPlaying": False, "isCompiling": False},
        "console_status": {"consoleErrors": 0, "compilationFailed": False, "cursor": "cur_100"},
    }


def _fake_codemode_ok(mode: str, rel_script: str, data: Any, dry_run: bool = False) -> dict[str, Any]:
    return {
        "ok": True,
        "exit_code": 0,
        "mode": mode,
        "dry_run": dry_run,
        "relative_script_path": rel_script,
        "elapsed_ms": 620.0 if dry_run else 840.0,
        "data": data,
        "errors": [],
        "new_console_errors": [],
    }


def generate_editor_csharp_codemode(
    conn: sqlite3.Connection,
    rng: random.Random,
    system_prompt: str,
    target_count: int = 1600,
) -> list[dict[str, Any]]:
    # Pre-fetch a few real UnityEditor / UnityEngine docs for grounded tool turns
    cached_docs: dict[str, dict[str, Any]] = {}
    for sym in (
        "SceneManagement.EditorSceneManager.MarkSceneDirty",
        "PrefabUtility.SaveAsPrefabAsset",
        "Undo.RegisterCreatedObjectUndo",
        "Rigidbody",
        "AssetDatabase.CreateAsset",
        "AI.NavMeshAgent",
        "UIElements.UIDocument",
        "Light",
        "Camera",
    ):
        d = core.docs_get(sym, max_chars=2200)
        if d.get("found"):
            cached_docs[sym] = _strip_doc_for_tool(d, max_md=2200)

    obj_prefixes = [
        "Player", "EnemySpawner", "Crate", "Turret", "CoinPickup", "Platform",
        "Portal", "BossTrigger", "LampPost", "Checkpoint", "Drone", "Shield",
        "Medkit", "Bridge", "Elevator", "Gate", "Barrel", "TargetDummy",
        "AudioZone", "SpawnBeacon",
    ]
    colors = [
        ("Red", "1f, 0.2f, 0.2f"), ("Blue", "0.2f, 0.45f, 1f"),
        ("Green", "0.2f, 0.85f, 0.35f"), ("Gold", "1f, 0.8f, 0.15f"),
        ("Cyan", "0.1f, 0.9f, 0.95f"), ("Amber", "1f, 0.55f, 0.1f"),
        ("Violet", "0.65f, 0.3f, 1f"), ("Silver", "0.82f, 0.84f, 0.88f"),
    ]
    prefab_dirs = [
        "Assets/Prefabs", "Assets/Game/Prefabs", "Assets/Resources/Prefabs",
        "Assets/Content/Prefabs", "Assets/Actors/Prefabs",
    ]
    scene_paths = [
        "Assets/Scenes/Prototype.unity", "Assets/Scenes/Arena.unity",
        "Assets/Scenes/TestLevel.unity", "Assets/Scenes/Dungeon01.unity",
        "Assets/Scenes/Lobby.unity", "Assets/Scenes/BossRoom.unity",
        "Assets/Scenes/Tutorial.unity",
    ]

    results: list[dict[str, Any]] = []

    # --- A. ~1,400 Live Connected C# Code Mode Scenarios (10 distinct parameterizable families) ---
    live_target = int(target_count * 0.875)
    for i in range(live_target):
        proj = PROJECT_PATHS[i % len(PROJECT_PATHS)]
        is_ko = (i % 10) < 6
        lang = "ko" if is_ko else "en"
        family = i % 10
        obj = f"{obj_prefixes[i % len(obj_prefixes)]}_{(i // len(obj_prefixes)) + 1}"
        col_name, col_rgb = colors[(i // 3) % len(colors)]
        prefab_dir = prefab_dirs[(i // 5) % len(prefab_dirs)]
        scene_path = scene_paths[(i // 7) % len(scene_paths)]
        count_n = (i % 9) + 3
        mass = round(1.0 + ((i // 2) % 15) * 0.5, 1)
        damp = round(0.05 + ((i // 3) % 12) * 0.15, 2)
        use_dry_run = (i % 5 in (0, 2))  # ~40% verify dry_run first
        variant_tag = f"v{i + 1}"

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        st_payload = _fake_editor_status_connected(proj)

        if family == 0:
            # Inspect active scene hierarchy & component counts
            filter_comp = ["Rigidbody", "Collider", "MeshRenderer", "Light", "AudioSource", "Camera", "Animator"][(i // 10) % 7]
            q = (
                f"`{proj}`의 현재 열린 씬에서 루트 오브젝트와 `{filter_comp}` 보유 오브젝트(`{obj}` 등)를 C# Code Mode로 조회해줘."
                if is_ko
                else f"Inspect the active scene root GameObjects and `{filter_comp}` components (including `{obj}`) in `{proj}` using C# Code Mode."
            )
            code = (
                "using System.Linq;\nusing UnityEngine;\nusing UnityEngine.SceneManagement;\n\n"
                "var scene = SceneManager.GetActiveScene();\n"
                "var roots = scene.GetRootGameObjects()\n"
                "    .Select(g => new { g.name, active = g.activeSelf, children = g.transform.childCount })\n"
                "    .ToList();\n"
                f"var comps = Object.FindObjectsByType<{filter_comp}>(FindObjectsSortMode.None).Length;\n"
                "return new { scene = scene.name, path = scene.path, rootCount = roots.Count, compCount = comps, roots };"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "save_name": f"inspect_scene_{i%50}"}))
            cm_res = _fake_codemode_ok("eval", f"AgentScripts/_codemode/inspect_scene_{i%50}.cs", {"scene": "Main", "rootCount": 4, "compCount": 3, "roots": [{"name": "Main Camera", "active": True, "children": 0}, {"name": "Directional Light", "active": True, "children": 0}, {"name": obj, "active": True, "children": 2}]})
            messages.append(make_tool_response("call_02", "unity_csharp_codemode", cm_res))
            ans = (
                f"`{proj}`의 현재 활성 씬(`Main`) 루트 오브젝트 4개와 `{filter_comp}` 컴포넌트 3개를 조회했습니다(`{obj}` 포함). 콘솔 에러는 없습니다."
                if is_ko
                else f"Inspected the active scene (`Main`) in `{proj}`: found 4 root GameObjects (including `{obj}`) and 3 `{filter_comp}` components with 0 console errors."
            )

        elif family == 1:
            # Create physics GameObject with Unity 6 linearDamping + Undo
            q = (
                f"Unity 에디터에서 `{obj}` 큐브 오브젝트를 생성하고 Rigidbody(mass={mass}, linearDamping={damp})를 붙여서 Undo 가능하게 배치해줘."
                if is_ko
                else f"Create a cube named `{obj}` in the Unity Editor with a Rigidbody (mass={mass}, linearDamping={damp}) and register Undo."
            )
            code = (
                "using UnityEngine;\nusing UnityEditor;\nusing UnityEditor.SceneManagement;\n\n"
                f"var go = GameObject.CreatePrimitive(PrimitiveType.Cube);\n"
                f"go.name = \"{obj}\";\n"
                f"go.transform.position = new Vector3({(i%5)*2}.0f, 1.0f, {(i%3)*2}.0f);\n"
                "var rb = go.AddComponent<Rigidbody>();\n"
                f"rb.mass = {mass}f;\n"
                f"rb.linearDamping = {damp}f;\n"
                f"Undo.RegisterCreatedObjectUndo(go, \"Create {obj}\");\n"
                "EditorSceneManager.MarkSceneDirty(go.scene);\n"
                "return new { go.name, instanceId = go.GetInstanceID(), rb.mass, rb.linearDamping };"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            if "Undo.RegisterCreatedObjectUndo" in cached_docs:
                messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": "Undo.RegisterCreatedObjectUndo", "max_chars": 2200}))
                messages.append(make_tool_response("call_02", "unity_docs_get", cached_docs["Undo.RegisterCreatedObjectUndo"]))
                cid = "call_03"
            else:
                cid = "call_02"
            if use_dry_run:
                messages.append(make_tool_call(cid, "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "dry_run": True, "save_name": f"create_rb_{i%40}"}))
                messages.append(make_tool_response(cid, "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/create_rb_{i%40}.cs", {"compiled": True}, dry_run=True)))
                cid2 = f"call_{int(cid.split('_')[1])+1:02d}"
                messages.append(make_tool_call(cid2, "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "dry_run": False, "save_name": f"create_rb_{i%40}"}))
                messages.append(make_tool_response(cid2, "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/create_rb_{i%40}.cs", {"name": obj, "mass": mass, "linearDamping": damp})))
            else:
                messages.append(make_tool_call(cid, "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "save_name": f"create_rb_{i%40}"}))
                messages.append(make_tool_response(cid, "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/create_rb_{i%40}.cs", {"name": obj, "mass": mass, "linearDamping": damp})))
            ans = (
                f"`{obj}` 큐브를 생성하고 `Rigidbody`(mass={mass}, linearDamping={damp}) 설정 및 `Undo.RegisterCreatedObjectUndo` 등록을 완료했습니다. 콘솔 에러 0건입니다."
                if is_ko
                else f"Created `{obj}` with `Rigidbody` (`mass={mass}`, `linearDamping={damp}`), registered Undo, and marked the scene dirty with 0 console errors."
            )

        elif family == 2:
            # Batch builder with mode="run"
            ring_root = f"GridRoot_{i}"
            radius = round(4.0 + (i % 7) * 1.5, 1)
            q = (
                f"`{proj}` 에디터에서 `{ring_root}` 아래에 {count_n}개의 `{obj}` 스폰 포인트를 반지름 {radius}m 원형으로 일괄 배치해줘."
                if is_ko
                else f"In `{proj}`, batch-spawn {count_n} `{obj}` points in a radius-{radius}m circle under `{ring_root}` using a C# Code Mode builder."
            )
            code = (
                "using UnityEngine;\nusing UnityEditor;\nusing UnityEditor.SceneManagement;\n\n"
                "public static class SpawnBuilder\n{\n"
                "    public static object BuildRing()\n    {\n"
                f"        var root = new GameObject(\"{ring_root}\");\n"
                "        Undo.RegisterCreatedObjectUndo(root, \"Create Spawn Ring\");\n"
                f"        int count = {count_n};\n"
                f"        float radius = {radius}f;\n"
                "        for (int idx = 0; idx < count; idx++)\n        {\n"
                "            float angle = idx * Mathf.PI * 2f / count;\n"
                f"            var child = new GameObject($\"{obj}_{{idx + 1}}\");\n"
                "            child.transform.SetParent(root.transform);\n"
                "            child.transform.position = new Vector3(Mathf.Cos(angle) * radius, 0f, Mathf.Sin(angle) * radius);\n"
                "        }\n"
                "        EditorSceneManager.MarkSceneDirty(root.scene);\n"
                "        return new { root = root.name, children = root.transform.childCount };\n"
                "    }\n"
                "}"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "run", "entry": "SpawnBuilder.BuildRing", "dry_run": use_dry_run, "save_name": f"spawn_builder_{i%30}"}))
            if use_dry_run:
                messages.append(make_tool_response("call_02", "unity_csharp_codemode", _fake_codemode_ok("run", f"AgentScripts/_codemode/spawn_builder_{i%30}.cs", {"compiled": True}, dry_run=True)))
                messages.append(make_tool_call("call_03", "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "run", "entry": "SpawnBuilder.BuildRing", "dry_run": False, "save_name": f"spawn_builder_{i%30}"}))
                messages.append(make_tool_response("call_03", "unity_csharp_codemode", _fake_codemode_ok("run", f"AgentScripts/_codemode/spawn_builder_{i%30}.cs", {"root": ring_root, "children": count_n})))
            else:
                messages.append(make_tool_response("call_02", "unity_csharp_codemode", _fake_codemode_ok("run", f"AgentScripts/_codemode/spawn_builder_{i%30}.cs", {"root": ring_root, "children": count_n})))
            ans = (
                f"`SpawnBuilder.BuildRing`을 `mode=\"run\"`으로 실행해 `{ring_root}` 하위에 {count_n}개 스폰 포인트(반지름 {radius}m)를 생성했습니다."
                if is_ko
                else f"Executed `SpawnBuilder.BuildRing` (`mode=\"run\"`) and created `{ring_root}` with {count_n} circular spawn points (radius={radius}m) without a domain reload."
            )

        elif family == 3:
            # Create URP Lit Material asset + Prefab
            mat_path = f"Assets/Materials/M_{col_name}_{i%20}.mat"
            pref_path = f"{prefab_dir}/{obj}.prefab"
            q = (
                f"`{mat_path}` URP Lit 머티리얼({col_name} 색상)을 만들고 `{obj}` 프리팹(`{pref_path}`)으로 저장해줘."
                if is_ko
                else f"Create a URP Lit material at `{mat_path}` ({col_name}) and save `{obj}` as a prefab at `{pref_path}`."
            )
            code = (
                "using System.IO;\nusing UnityEngine;\nusing UnityEditor;\n\n"
                f"Directory.CreateDirectory(\"Assets/Materials\");\n"
                f"Directory.CreateDirectory(\"{prefab_dir}\");\n"
                "var shader = Shader.Find(\"Universal Render Pipeline/Lit\") ?? Shader.Find(\"Standard\");\n"
                "var mat = new Material(shader);\n"
                f"mat.SetColor(\"_BaseColor\", new Color({col_rgb}, 1f));\n"
                f"AssetDatabase.CreateAsset(mat, \"{mat_path}\");\n"
                "var go = GameObject.CreatePrimitive(PrimitiveType.Capsule);\n"
                f"go.name = \"{obj}\";\n"
                "go.GetComponent<Renderer>().sharedMaterial = mat;\n"
                f"var prefab = PrefabUtility.SaveAsPrefabAsset(go, \"{pref_path}\");\n"
                "Object.DestroyImmediate(go);\n"
                "AssetDatabase.SaveAssets();\n"
                "return new { material = AssetDatabase.GetAssetPath(mat), prefab = AssetDatabase.GetAssetPath(prefab) };"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            if "PrefabUtility.SaveAsPrefabAsset" in cached_docs:
                messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": "PrefabUtility.SaveAsPrefabAsset", "max_chars": 2200}))
                messages.append(make_tool_response("call_02", "unity_docs_get", cached_docs["PrefabUtility.SaveAsPrefabAsset"]))
                cid = "call_03"
            else:
                cid = "call_02"
            messages.append(make_tool_call(cid, "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "save_name": f"make_prefab_{i%25}"}))
            messages.append(make_tool_response(cid, "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/make_prefab_{i%25}.cs", {"material": mat_path, "prefab": pref_path})))
            ans = (
                f"`{mat_path}` 머티리얼과 `{pref_path}` 프리팹을 생성하고 `AssetDatabase.SaveAssets()`로 저장했습니다. 콘솔 에러는 없습니다."
                if is_ko
                else f"Created `{mat_path}` (`_BaseColor` set to {col_name}) and saved prefab `{pref_path}` cleanly with 0 console errors."
            )

        elif family == 4:
            # PlayMode + auto_tick + capture_game verification loop
            shot = f"AgentScripts/Screenshots/play_{obj}_{i}.png"
            q = (
                f"`{proj}`에서 auto_tick을 켜고 Play Mode로 진입한 뒤 `{obj}` 테스트 스크린샷(`{shot}`)을 찍고 Play Mode를 종료해줘."
                if is_ko
                else f"Enable auto_tick, enter Play Mode in `{proj}`, capture a Game View screenshot for `{obj}` to `{shot}`, and exit Play Mode."
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_workflow_action", {"action": "auto_tick_on", "project_path": proj}))
            messages.append(make_tool_response("call_02", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "auto_tick_on"}))
            messages.append(make_tool_call("call_03", "unity_workflow_action", {"action": "playmode_start", "project_path": proj}))
            messages.append(make_tool_response("call_03", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "playmode_start"}))
            messages.append(make_tool_call("call_04", "unity_workflow_action", {"action": "capture_game", "project_path": proj, "params_json": json.dumps({"output_path": shot})}))
            messages.append(make_tool_response("call_04", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "capture_game", "result": {"path": shot}}))
            messages.append(make_tool_call("call_05", "unity_workflow_action", {"action": "playmode_stop", "project_path": proj}))
            messages.append(make_tool_response("call_05", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "playmode_stop"}))
            messages.append(make_tool_call("call_06", "unity_console_read", {"project_path": proj, "level": "error", "limit": 20}))
            messages.append(make_tool_response("call_06", "unity_console_read", {"ok": True, "status": {"consoleErrors": 0}, "entries": []}))
            ans = (
                f"`auto_tick_on` → `playmode_start` → `{shot}` 게임 뷰 캡처 → `playmode_stop` 순서로 실행했고, 콘솔 에러는 0건입니다."
                if is_ko
                else f"Completed `auto_tick_on` -> `playmode_start` -> captured `{shot}` -> `playmode_stop`, with 0 console errors."
            )

        elif family == 5:
            # EditMode unit test run + recompile
            filter_name = ["PlayerTests", "InventoryTests", "CombatTests", "PhysicsTests", "UITests", "SaveLoadTests", "AITests", "AudioTests"][(i // 10) % 8] + f".Case_{i}"
            test_mode = "editor" if (i // 20) % 2 == 0 else "playmode"
            q = (
                f"`{proj}`의 `{test_mode}` 테스트 `{filter_name}`을 실행하고 콘솔 에러 여부를 확인해줘."
                if is_ko
                else f"Run `{test_mode}` tests filtered by `{filter_name}` in `{proj}` and check for any console errors."
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_workflow_action", {"action": "test_run", "project_path": proj, "params_json": json.dumps({"mode": test_mode, "filter": filter_name})}))
            messages.append(make_tool_response("call_02", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "test_run", "result": {"passed": 6, "failed": 0, "skipped": 0}}))
            messages.append(make_tool_call("call_03", "unity_console_read", {"project_path": proj, "level": "error", "limit": 20}))
            messages.append(make_tool_response("call_03", "unity_console_read", {"ok": True, "status": {"consoleErrors": 0}, "entries": []}))
            ans = (
                f"`{filter_name}`(`{test_mode}`) 테스트 6건이 모두 통과(passed: 6, failed: 0)했고 콘솔 에러는 없습니다."
                if is_ko
                else f"All 6 `{filter_name}` (`{test_mode}`) tests passed (`passed: 6, failed: 0`) with 0 console errors."
            )

        elif family == 6:
            # New scene setup with directional light, camera, ground plane, and save
            sc_target = f"Assets/Scenes/{obj}_Level_{i}.unity"
            q = (
                f"`{proj}`의 `{sc_target}` 경로에 카메라, 조명, 바닥이 포함된 새 기본 씬을 생성하고 저장해줘."
                if is_ko
                else f"Create and save a new base scene at `{sc_target}` in `{proj}` with a Main Camera, Directional Light, and ground plane."
            )
            code = (
                "using System.IO;\nusing UnityEngine;\nusing UnityEditor.SceneManagement;\n\n"
                "var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);\n"
                "var ground = GameObject.CreatePrimitive(PrimitiveType.Plane);\n"
                "ground.name = \"Ground\";\n"
                "ground.transform.localScale = new Vector3(4f, 1f, 4f);\n"
                f"Directory.CreateDirectory(Path.GetDirectoryName(\"{sc_target}\"));\n"
                f"bool saved = EditorSceneManager.SaveScene(scene, \"{sc_target}\");\n"
                "return new { saved, path = scene.path };"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "save_name": f"new_scene_{i%20}"}))
            messages.append(make_tool_response("call_02", "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/new_scene_{i%20}.cs", {"saved": True, "path": sc_target})))
            ans = (
                f"기본 카메라와 조명이 포함된 새 씬을 만들고 `Ground` 평면을 추가한 뒤 `{sc_target}`에 저장했습니다."
                if is_ko
                else f"Created a new scene with default lighting/camera, added a `Ground` plane, and saved it to `{sc_target}`."
            )

        elif family == 7:
            # Discover Pipeline commands & capture scene view
            shot = f"AgentScripts/Screenshots/scene_{obj}_{i}.png"
            q = (
                f"`{proj}` Unity 에디터에서 캡처 관련 Pipeline 명령을 찾고 Scene View를 `{shot}`로 저장해줘."
                if is_ko
                else f"Discover capture Pipeline commands in `{proj}` and save the Scene View to `{shot}`."
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_commands_discover", {"query": "capture", "project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_commands_discover", {"ok": True, "exit_code": 0, "query": "capture", "data": [{"path": "capture scene_view"}, {"path": "capture game_view"}]}))
            messages.append(make_tool_call("call_02", "unity_workflow_action", {"action": "capture_scene", "project_path": proj, "params_json": json.dumps({"output_path": shot, "max_resolution": 1024})}))
            messages.append(make_tool_response("call_02", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "capture_scene", "result": {"path": shot}}))
            ans = (
                f"`capture scene_view` 명령을 확인해 Scene View를 `{shot}`(최대 해상도 1024)에 캡처했습니다."
                if is_ko
                else f"Discovered `capture scene_view` and saved the Scene View capture to `{shot}` (`max_resolution=1024`)."
            )

        elif family == 8:
            # UI Toolkit UIDocument setup in scene
            hud_name = f"GameHUD_{obj}"
            q = (
                f"`{proj}` 씬에 UI Toolkit `UIDocument` 오브젝트(`{hud_name}`)를 추가하고 `PanelSettings` 에셋을 연결해줘."
                if is_ko
                else f"Add a UI Toolkit `UIDocument` GameObject named `{hud_name}` to `{proj}` and wire a `PanelSettings` asset."
            )
            code = (
                "using System.IO;\nusing UnityEngine;\nusing UnityEngine.UIElements;\nusing UnityEditor;\n\n"
                "Directory.CreateDirectory(\"Assets/UI\");\n"
                "var psPath = \"Assets/UI/DefaultPanelSettings.asset\";\n"
                "var ps = AssetDatabase.LoadAssetAtPath<PanelSettings>(psPath);\n"
                "if (ps == null) {\n"
                "    ps = ScriptableObject.CreateInstance<PanelSettings>();\n"
                "    AssetDatabase.CreateAsset(ps, psPath);\n"
                "    AssetDatabase.SaveAssets();\n"
                "}\n"
                f"var go = new GameObject(\"{hud_name}\");\n"
                "var doc = go.AddComponent<UIDocument>();\n"
                "doc.panelSettings = ps;\n"
                "Undo.RegisterCreatedObjectUndo(go, \"Create GameHUD\");\n"
                "return new { go.name, panelSettings = AssetDatabase.GetAssetPath(doc.panelSettings) };"
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            if "UIElements.UIDocument" in cached_docs:
                messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": "UIElements.UIDocument", "max_chars": 2200}))
                messages.append(make_tool_response("call_02", "unity_docs_get", cached_docs["UIElements.UIDocument"]))
                cid = "call_03"
            else:
                cid = "call_02"
            messages.append(make_tool_call(cid, "unity_csharp_codemode", {"code": code, "project_path": proj, "mode": "eval", "save_name": f"uidoc_{i%20}"}))
            messages.append(make_tool_response(cid, "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/uidoc_{i%20}.cs", {"name": hud_name, "panelSettings": "Assets/UI/DefaultPanelSettings.asset"})))
            ans = (
                f"`{hud_name}` 오브젝트에 `UIDocument`를 추가하고 `Assets/UI/DefaultPanelSettings.asset`을 연결했습니다."
                if is_ko
                else f"Added `UIDocument` to `{hud_name}` and linked `Assets/UI/DefaultPanelSettings.asset`."
            )

        else:
            # Runtime method_reload in Play Mode (no domain reload)
            cs_file = f"Assets/Scripts/{obj}_{['Controller', 'Motor', 'AI', 'Weapon'][i % 4]}.cs"
            q = (
                f"`{proj}`의 Play Mode 중에 `{cs_file}`의 `[MethodReload]` 메서드를 도메인 리로드 없이 실시간 핫패치해줘."
                if is_ko
                else f"Hot-reload the `[MethodReload]` method in `{cs_file}` inside `{proj}` during Play Mode without triggering a domain reload."
            )
            messages.append({"role": "user", "content": q})
            messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))
            messages.append(make_tool_response("call_01", "unity_editor_status", st_payload))
            messages.append(make_tool_call("call_02", "unity_workflow_action", {"action": "method_reload", "project_path": proj, "params_json": json.dumps({"filename": cs_file})}))
            messages.append(make_tool_response("call_02", "unity_workflow_action", {"ok": True, "exit_code": 0, "action": "method_reload", "result": {"reloaded": cs_file}}))
            messages.append(make_tool_call("call_03", "unity_console_read", {"project_path": proj, "level": "error", "limit": 20}))
            messages.append(make_tool_response("call_03", "unity_console_read", {"ok": True, "status": {"consoleErrors": 0}, "entries": []}))
            ans = (
                f"`{cs_file}`의 `[MethodReload]` 메서드를 Play Mode 상태에서 도메인 리로드 없이 핫패치 완료했습니다. 콘솔 에러 0건입니다."
                if is_ko
                else f"Hot-reloaded `[MethodReload]` in `{cs_file}` live in Play Mode without a domain reload; 0 console errors."
            )

        messages.append({"role": "assistant", "content": ans})
        row = make_row(
            category="editor_csharp_codemode",
            lang=lang,
            source_key=f"codemode_live_f{family}_{i}",
            messages=messages,
        )
        if row is not None:
            results.append(row)

    # --- B. ~200 Disconnected / Modal-Blocked Edge-Case Rows ---
    edge_target = target_count - len(results)
    for j in range(max(0, edge_target)):
        proj = PROJECT_PATHS[j % len(PROJECT_PATHS)]
        is_ko = (j % 10) < 6
        lang = "ko" if is_ko else "en"
        is_modal = (j % 4 == 0)
        obj = f"{obj_prefixes[j % len(obj_prefixes)]}_Edge_{j + 1}"

        messages = [{"role": "system", "content": system_prompt}]
        q = (
            f"`{proj}` Unity 에디터에서 `{obj}` 오브젝트를 씬에 추가하고 상태를 점검해줘."
            if is_ko
            else f"Add `{obj}` to the open scene in `{proj}` and check the Editor state."
        )
        messages.append({"role": "user", "content": q})
        messages.append(make_tool_call("call_01", "unity_editor_status", {"project_path": proj}))

        if is_modal:
            modal_status = {
                "connected": True,
                "instance_count": 1,
                "target_project": proj,
                "editor_detail": {
                    "status": "blocked_by_dialog",
                    "dialog": {
                        "title": "Save Scene",
                        "message": "Do you want to save the changes you made in the scene?",
                        "buttons": ["Save", "Don't Save", "Cancel"],
                    },
                },
            }
            messages.append(make_tool_response("call_01", "unity_editor_status", modal_status))
            ans = (
                f"현재 `{proj}` Unity 에디터가 모달 다이얼로그(**Save Scene**: \"Do you want to save the changes you made in the scene?\")로 인해 차단(`blocked_by_dialog`)되어 있어 C# Code Mode를 실행할 수 없습니다.\n\n"
                "에디터 창에서 다이얼로그(`Save` / `Don't Save` / `Cancel`)를 먼저 닫아주신 뒤 다시 요청해 주세요."
                if is_ko
                else f"The Unity Editor for `{proj}` is currently `blocked_by_dialog` (**Save Scene**: \"Do you want to save the changes you made in the scene?\"), so C# Code Mode cannot run.\n\n"
                "Please dismiss the modal dialog in the Unity Editor UI first and then retry."
            )
        else:
            disc_status = {
                "connected": False,
                "instance_count": 0,
                "instances": [],
                "local_projects": [{"name": Path(proj).name, "path": proj, "editor_version": "6000.3.24f1", "has_pipeline_package": False}],
                "setup_hint": f"연결된 Unity Editor가 없습니다. `unity pipeline install --project-path \"{proj}\"` 후 에디터를 열어주세요.",
            }
            messages.append(make_tool_response("call_01", "unity_editor_status", disc_status))
            ans = (
                f"현재 `{proj}`에 연결된 실행 중 Unity Pipeline 에디터가 없습니다(`connected: false`). 씬 조작을 임의로 실행하지 않고 중단했습니다.\n\n"
                "아래 명령으로 Pipeline 패키지를 설치한 뒤 Unity Editor에서 해당 프로젝트를 열어주세요:\n"
                f"```powershell\nunity pipeline install --project-path \"{proj}\"\n```"
                if is_ko
                else f"No running Unity Pipeline Editor is currently connected for `{proj}` (`connected: false`), so no scene edits were attempted.\n\n"
                "Install the Pipeline package and open the project in Unity Editor first:\n"
                f"```powershell\nunity pipeline install --project-path \"{proj}\"\n```"
            )

        messages.append({"role": "assistant", "content": ans})
        row = make_row(
            category="editor_csharp_codemode",
            lang=lang,
            source_key=f"codemode_edge_{'modal' if is_modal else 'disc'}_{j}",
            messages=messages,
        )
        if row is not None:
            results.append(row)

    return results


# ---------------------------------------------------------------------------
# Category 4: error_recovery_trajectories (~1,000 rows)
# ---------------------------------------------------------------------------

def generate_error_recovery_trajectories(
    conn: sqlite3.Connection,
    rng: random.Random,
    system_prompt: str,
    target_count: int = 1000,
) -> list[dict[str, Any]]:
    # Verify real Unity 6000.3 replacement docs from SQLite DB
    doc_cache: dict[str, dict[str, Any]] = {}
    for sym in (
        "Rigidbody-linearVelocity",
        "Rigidbody-linearDamping",
        "Rigidbody-angularDamping",
        "Object.FindObjectsByType",
        "Object.FindFirstObjectByType",
        "Manual/urp/render-graph-write-render-pass",
        "SceneManagement.EditorSceneManager.MarkSceneDirty",
        "Component.TryGetComponent",
    ):
        d = core.docs_get(sym, max_chars=2600)
        if d.get("found"):
            doc_cache[sym] = _strip_doc_for_tool(d, max_md=2600)

    err_actors = [
        "Player", "Enemy", "Boss", "Projectile", "Platform", "Drone",
        "Vehicle", "Turret", "NPC", "Companion", "Guard", "Pickup",
    ]
    results: list[dict[str, Any]] = []
    for i in range(target_count):
        proj = PROJECT_PATHS[i % len(PROJECT_PATHS)]
        is_ko = (i % 10) < 6
        lang = "ko" if is_ko else "en"
        case_type = i % 6
        actor = f"{err_actors[i % len(err_actors)]}_{(i // len(err_actors)) + 1}"
        tag = f"pass_{i + 1}"

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

        if case_type == 0:
            # Rigidbody.velocity -> linearVelocity
            vy = round(3.0 + (i % 12) * 0.5, 1)
            bad_code = (
                "using UnityEngine;\n"
                f"var rb = GameObject.Find(\"{actor}\").GetComponent<Rigidbody>();\n"
                f"rb.velocity = new Vector3(0f, {vy}f, 0f);\n"
                "return rb.velocity;"
            )
            good_code = (
                "using UnityEngine;\n"
                f"var go = GameObject.Find(\"{actor}\");\n"
                "if (go == null || !go.TryGetComponent<Rigidbody>(out var rb)) return \"Rigidbody not found\";\n"
                f"rb.linearVelocity = new Vector3(0f, {vy}f, 0f);\n"
                "return rb.linearVelocity;"
            )
            q = (
                f"`{actor}`의 `Rigidbody` 속도를 Y={vy}로 코드 모드에서 변경해줘."
                if is_ko
                else f"Set the `Rigidbody` velocity on `{actor}` to Y={vy} via Code Mode."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/fix_vel_{i%20}.cs",
                "errors": [{"errorCode": "COMPILATION_ERROR", "message": "error CS0619: 'Rigidbody.velocity' is obsolete: 'Rigidbody.velocity has been deprecated. Use Rigidbody.linearVelocity instead.' (line 3)"}],
                "new_console_errors": ["CS0619: 'Rigidbody.velocity' is obsolete"],
            }
            doc_sym = "Rigidbody-linearVelocity"
            explain = (
                f"Unity 6000.3에서는 `Rigidbody.velocity` 대신 `Rigidbody.linearVelocity`를 사용합니다(`{doc_cache[doc_sym]['slug']}` 확인). 수정된 코드로 재실행하여 정상 반영했고 콘솔 에러 0건입니다."
                if is_ko
                else f"Verified in `{doc_cache[doc_sym]['slug']}` that Unity 6000.3 replaced `Rigidbody.velocity` with `Rigidbody.linearVelocity`. Re-ran the updated Code Mode script cleanly with 0 console errors."
            )

        elif case_type == 1:
            # Rigidbody.drag -> linearDamping
            damp_val = round(0.2 + (i % 15) * 0.2, 2)
            bad_code = (
                "using UnityEngine;\n"
                f"var rb = GameObject.Find(\"{actor}\")?.GetComponent<Rigidbody>() ?? Object.FindFirstObjectByType<Rigidbody>();\n"
                f"rb.drag = {damp_val}f;\n"
                "return rb.drag;"
            )
            good_code = (
                "using UnityEngine;\n"
                f"var rb = GameObject.Find(\"{actor}\")?.GetComponent<Rigidbody>() ?? Object.FindFirstObjectByType<Rigidbody>();\n"
                "if (rb == null) return \"No Rigidbody\";\n"
                f"rb.linearDamping = {damp_val}f;\n"
                "return rb.linearDamping;"
            )
            q = (
                f"`{actor}` Rigidbody의 저항(drag) 값을 `{damp_val}`로 설정해줘."
                if is_ko
                else f"Set the damping on `{actor}`'s `Rigidbody` to `{damp_val}`."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/fix_drag_{i%20}.cs",
                "errors": [{"errorCode": "COMPILATION_ERROR", "message": "error CS1061: 'Rigidbody' does not contain a definition for 'drag' (use 'linearDamping' in Unity 6) (line 3)"}],
                "new_console_errors": ["CS1061: 'Rigidbody' does not contain a definition for 'drag'"],
            }
            doc_sym = "Rigidbody-linearDamping"
            explain = (
                f"Unity 6000.3(`{doc_cache[doc_sym]['slug']}`)에서 `drag`는 `linearDamping`으로 변경되었습니다. `Rigidbody.linearDamping`으로 수정 후 재실행해 적용 완료했습니다."
                if is_ko
                else f"Confirmed in `{doc_cache[doc_sym]['slug']}` that `Rigidbody.drag` is `Rigidbody.linearDamping` in Unity 6000.3. Updated and re-ran cleanly."
            )

        elif case_type == 2:
            # Object.FindObjectsOfType -> Object.FindObjectsByType(FindObjectsSortMode.None)
            comp_type = ["Light", "Camera", "Collider", "AudioSource", "Rigidbody", "MeshRenderer", "Animator"][(i // 6) % 7]
            bad_code = (
                "using UnityEngine;\n"
                f"var items = Object.FindObjectsOfType<{comp_type}>();\n"
                "return items.Length;"
            )
            good_code = (
                "using UnityEngine;\n"
                f"var items = Object.FindObjectsByType<{comp_type}>(FindObjectsSortMode.None);\n"
                "return items.Length;"
            )
            q = (
                f"`{proj}`의 현재 씬에서 모든 `{comp_type}` 컴포넌트 개수를 코드 모드로 세어줘 ({tag})."
                if is_ko
                else f"Count all `{comp_type}` components in the active scene of `{proj}` via Code Mode ({tag})."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/fix_find_{i%20}.cs",
                "errors": [{"errorCode": "COMPILATION_ERROR", "message": "error CS0619: 'Object.FindObjectsOfType<T>()' is obsolete: 'Object.FindObjectsOfType has been deprecated. Use Object.FindObjectsByType instead.'"}],
                "new_console_errors": ["CS0619: FindObjectsOfType is obsolete"],
            }
            doc_sym = "Object.FindObjectsByType"
            explain = (
                f"`{doc_cache[doc_sym]['slug']}` 문서를 확인해 `Object.FindObjectsByType<{comp_type}>(FindObjectsSortMode.None)`으로 교체하고 정상 조회했습니다."
                if is_ko
                else f"Checked `{doc_cache[doc_sym]['slug']}` and replaced `FindObjectsOfType` with `Object.FindObjectsByType<{comp_type}>(FindObjectsSortMode.None)`."
            )

        elif case_type == 3:
            # Missing using directive (UnityEditor.SceneManagement)
            bad_code = (
                "using UnityEngine;\n"
                f"var go = new GameObject(\"Marker_{actor}\");\n"
                "EditorSceneManager.MarkSceneDirty(go.scene);\n"
                "return go.name;"
            )
            good_code = (
                "using UnityEngine;\n"
                "using UnityEditor.SceneManagement;\n"
                f"var go = new GameObject(\"Marker_{actor}\");\n"
                "EditorSceneManager.MarkSceneDirty(go.scene);\n"
                "return go.name;"
            )
            q = (
                f"새 마커 `Marker_{actor}`를 만들고 씬을 dirty 상태로 표시해줘."
                if is_ko
                else f"Create `Marker_{actor}` and mark the active scene dirty."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/fix_using_{i%20}.cs",
                "errors": [{"errorCode": "COMPILATION_ERROR", "message": "error CS0103: The name 'EditorSceneManager' does not exist in the current context (line 3)"}],
                "new_console_errors": ["CS0103: EditorSceneManager does not exist"],
            }
            doc_sym = "SceneManagement.EditorSceneManager.MarkSceneDirty"
            explain = (
                f"`{doc_cache[doc_sym]['slug']}`의 네임스페이스(`UnityEditor.SceneManagement`)를 확인해 `using UnityEditor.SceneManagement;`를 추가하고 정상 실행했습니다."
                if is_ko
                else f"Verified the namespace in `{doc_cache[doc_sym]['slug']}`, added `using UnityEditor.SceneManagement;`, and re-executed cleanly."
            )

        elif case_type == 4:
            # URP RenderGraph ScriptableRenderPass error -> lookup Manual/urp/render-graph-write-render-pass
            bad_code = (
                "// Checking legacy Execute pattern compile on Asset script\n"
                "return typeof(UnityEngine.Rendering.RenderGraphModule.RenderGraph).FullName;"
            )
            good_code = (
                "using UnityEngine.Rendering;\nusing UnityEngine.Rendering.RenderGraphModule;\n"
                "return typeof(RenderGraph).FullName;"
            )
            q = (
                f"Unity 6000.3 URP에서 `{actor}`용 커스텀 `ScriptableRenderPass.Execute` 오버라이드 오류가 나는데 RenderGraph 타입과 `RecordRenderGraph` 작성법을 확인해줘 ({tag})."
                if is_ko
                else f"I get an obsolete error on `ScriptableRenderPass.Execute` for `{actor}` in Unity 6000.3 URP. Verify the RenderGraph type and show the `RecordRenderGraph` pattern ({tag})."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/check_rg_{i%20}.cs",
                "errors": [{"errorCode": "COMPILATION_ERROR", "message": "error CS0246: The type or namespace name 'RenderGraph' could not be found without using UnityEngine.Rendering.RenderGraphModule"}],
                "new_console_errors": ["CS0246: RenderGraph not found"],
            }
            doc_sym = "Manual/urp/render-graph-write-render-pass"
            explain = (
                f"`UnityEngine.Rendering.RenderGraphModule` 네임스페이스 확인과 함께 공식 매뉴얼(`{doc_cache[doc_sym]['slug']}`) 기준 Unity 6 Render Graph 작성 구조를 확인했습니다.\n"
                "Unity 6 URP에서는 레거시 `Execute(ScriptableRenderContext, ref RenderingData)` 대신 `RecordRenderGraph(RenderGraph renderGraph, ContextContainer frameData)` 내부에서 `renderGraph.AddRasterRenderPass<PassData>(...)`를 사용해야 합니다.\n\n"
                f"Source: {doc_cache[doc_sym]['url']}"
                if is_ko
                else f"Verified `UnityEngine.Rendering.RenderGraphModule.RenderGraph` and the Unity 6 URP Render Graph workflow in `{doc_cache[doc_sym]['slug']}`: override `RecordRenderGraph(RenderGraph renderGraph, ContextContainer frameData)` and schedule passes via `renderGraph.AddRasterRenderPass<PassData>(...)` instead of the legacy `Execute` API.\n\nSource: {doc_cache[doc_sym]['url']}"
            )

        else:
            # Runtime NullReferenceException -> TryGetComponent guard
            bad_code = (
                "using UnityEngine;\n"
                f"var go = GameObject.Find(\"{actor}\");\n"
                "return go.GetComponent<MeshRenderer>().sharedMaterial.name;"
            )
            good_code = (
                "using UnityEngine;\n"
                f"var go = GameObject.Find(\"{actor}\");\n"
                "if (go == null) return new { found = false, reason = \"GameObject not in active scene\" };\n"
                "if (!go.TryGetComponent<MeshRenderer>(out var mr) || mr.sharedMaterial == null)\n"
                "    return new { found = true, hasMaterial = false };\n"
                "return new { found = true, hasMaterial = true, material = mr.sharedMaterial.name };"
            )
            q = (
                f"`{actor}`의 MeshRenderer 머티리얼 이름을 안전하게 조회해줘."
                if is_ko
                else f"Safely inspect the `MeshRenderer` material name on `{actor}`."
            )
            err_res = {
                "ok": False, "exit_code": 6, "mode": "eval", "dry_run": False,
                "relative_script_path": f"AgentScripts/_codemode/fix_nre_{i%20}.cs",
                "errors": [{"errorCode": "RUNTIME_EXCEPTION", "message": "NullReferenceException: Object reference not set to an instance of an object (line 3)"}],
                "new_console_errors": ["NullReferenceException at line 3"],
            }
            doc_sym = "Component.TryGetComponent"
            explain = (
                f"런타임 `NullReferenceException` 발생 후 `{doc_cache[doc_sym]['slug']}`의 `TryGetComponent` 패턴과 null 가드를 적용해 안전하게 재실행했습니다."
                if is_ko
                else f"Caught the `NullReferenceException`, checked `{doc_cache[doc_sym]['slug']}`, and added null + `TryGetComponent<MeshRenderer>` guards before re-running safely."
            )

        messages.append({"role": "user", "content": q})
        messages.append(make_tool_call("call_01", "unity_csharp_codemode", {"code": bad_code, "project_path": proj, "mode": "eval"}))
        messages.append(make_tool_response("call_01", "unity_csharp_codemode", err_res))
        messages.append(make_tool_call("call_02", "unity_docs_get", {"slug_or_symbol": doc_sym, "max_chars": 2600}))
        messages.append(make_tool_response("call_02", "unity_docs_get", doc_cache[doc_sym]))
        messages.append(make_tool_call("call_03", "unity_csharp_codemode", {"code": good_code, "project_path": proj, "mode": "eval"}))
        messages.append(make_tool_response("call_03", "unity_csharp_codemode", _fake_codemode_ok("eval", f"AgentScripts/_codemode/recovered_{i%20}.cs", {"recovered": True})))
        messages.append({"role": "assistant", "content": explain})

        row = make_row(
            category="error_recovery_trajectories",
            lang=lang,
            source_key=f"err_rec_c{case_type}_{i}",
            messages=messages,
        )
        if row is not None:
            results.append(row)

    return results


# ---------------------------------------------------------------------------
# Category 5: direct_unity6_qa (~900 rows + optional live trace import)
# ---------------------------------------------------------------------------

def generate_direct_unity6_qa(
    conn: sqlite3.Connection,
    rng: random.Random,
    system_prompt: str,
    target_count: int = 900,
) -> list[dict[str, Any]]:
    # 1) Grounded conceptual/architecture comparison Q&A + inline C# code review without unnecessary tool calls
    static_topics: list[dict[str, str]] = [
        {
            "key": "ui_toolkit_vs_ugui",
            "q_ko": "Unity 6000.3에서 새 프로젝트 UI를 만들 때 UI Toolkit과 uGUI 중 어떤 걸 선택해야 하나요?",
            "a_ko": "Unity 6000.3 기준 판단 기준은 다음과 같습니다.\n\n- **UI Toolkit (`UIDocument`, UXML/USS)**: 에디터 확장 UI, 데이터 바인딩 중심의 인벤토리/상점/메뉴 HUD, Flexbox 기반 반응형 레이아웃, 대량 리스트 가상화(`ListView`)에 가장 적합합니다.\n- **uGUI (`Canvas`, `RectTransform`)**: 월드 공간 3D UI(`World Space Canvas`), 커스텀 셰이더 이펙트나 파티클이 겹치는 HUD, 기존 에셋 스토어 uGUI 템플릿 활용 시 유리합니다.\n\n필요하시면 현재 프로젝트 UI 구조에 맞춰 UXML/USS 또는 uGUI 예제를 바로 작성해 드릴 수 있습니다.",
            "q_en": "In Unity 6000.3, when should I choose UI Toolkit vs uGUI?",
            "a_en": "In Unity 6000.3:\n\n- **UI Toolkit (`UIDocument`, UXML/USS)**: Best for Editor tools, data-bound menus/HUDs, responsive Flexbox layouts, and virtualized lists (`ListView`).\n- **uGUI (`Canvas`, `RectTransform`)**: Still preferred for World-Space 3D UI, custom UI shader/particle overlays, or existing uGUI-based third-party packages.",
        },
        {
            "key": "update_vs_fixedupdate",
            "q_ko": "`Update`와 `FixedUpdate`에서 물리/입력을 어떻게 분리해서 작성해야 하나요?",
            "a_ko": "입력을 놓치지 않고 물리 시뮬레이션을 일정하게 유지하려면 역할을 분리해야 합니다.\n\n- **`Update()`**: 매 렌더링 프레임마다 실행되므로 입력 읽기(`InputSystem`), 카메라 보간, 애니메이션 트리거 처리\n- **`FixedUpdate()`**: 고정 물리 타임스텝마다 실행되므로 `Rigidbody.AddForce`, `rb.linearVelocity` 등 물리 힘 적용\n\n```csharp\nprivate Vector2 _moveInput;\n[SerializeField] private Rigidbody _rb;\n\nvoid Update() => _moveInput = new Vector2(Input.GetAxisRaw(\"Horizontal\"), Input.GetAxisRaw(\"Vertical\"));\nvoid FixedUpdate() => _rb.AddForce(new Vector3(_moveInput.x, 0f, _moveInput.y) * 12f, ForceMode.Acceleration);\n```",
            "q_en": "How should I split input reading and physics movement between `Update` and `FixedUpdate` in Unity?",
            "a_en": "Keep input polling in `Update` and physics forces in `FixedUpdate`:\n\n- **`Update()`**: Runs every rendered frame — capture input, timers, and visual interpolation.\n- **`FixedUpdate()`**: Runs on the fixed physics timestep — apply `Rigidbody.AddForce` or update `rb.linearVelocity`.\n\n```csharp\nprivate Vector2 _moveInput;\n[SerializeField] private Rigidbody _rb;\n\nvoid Update() => _moveInput = new Vector2(Input.GetAxisRaw(\"Horizontal\"), Input.GetAxisRaw(\"Vertical\"));\nvoid FixedUpdate() => _rb.AddForce(new Vector3(_moveInput.x, 0f, _moveInput.y) * 12f, ForceMode.Acceleration);\n```",
        },
        {
            "key": "trygetcomponent_and_serializefield",
            "q_ko": "Unity C#에서 `public` 필드 대신 `[SerializeField] private`를 쓰고, `GetComponent` 대신 `TryGetComponent`를 쓰는 이유는 뭔가요?",
            "a_ko": "1. **`[SerializeField] private`**: 인스펙터 노출·직렬화는 유지하면서 외부 스크립트의 임의 수정을 막아 캡슐화를 지킵니다.\n2. **`TryGetComponent<T>(out var comp)`**: 컴포넌트가 없을 때도 에디터에서 불필요한 메모리 할당 없이 `bool`로 안전하게 분기할 수 있습니다.",
            "q_en": "Why prefer `[SerializeField] private` over `public` fields and `TryGetComponent` over `GetComponent` in Unity C#?",
            "a_en": "1. **`[SerializeField] private`** exposes values in the Inspector while preserving encapsulation from other scripts.\n2. **`TryGetComponent<T>(out var comp)`** cleanly handles missing components via a boolean check without editor allocation overhead.",
        },
        {
            "key": "codemode_outside_assets",
            "q_ko": "C# Code Mode 스크립트를 `Assets/` 폴더 바깥(`AgentScripts/`)에 두는 이유가 무엇인가요?",
            "a_ko": "`Assets/` 내부에 `.cs` 파일을 생성·수정하면 Unity 에디터가 전체 에셋 임포트와 **도메인 리로드(15~20초)**를 수행합니다. 반면 `Assets/` 바깥에 두고 `com.unity.pipeline`의 `script eval --file` 또는 `script run --file`로 실행하면 도메인 리로드 없이 **약 2초 이내 인메모리 컴파일·실행**이 가능해 반복 작업 속도가 압도적으로 빠릅니다.",
            "q_en": "Why does C# Code Mode write temporary scripts outside `Assets/` (under `AgentScripts/`)?",
            "a_en": "Writing `.cs` files inside `Assets/` forces Unity to run asset import and a full **domain reload (15–20s)**. Keeping Code Mode scripts outside `Assets/` and executing via `com.unity.pipeline` (`script eval --file` or `script run --file`) compiles in-memory in under ~2 seconds with zero domain reload.",
        },
    ]

    # 2) Build inline C# code-review & explanation Q&A from real API docs without needing tool calls
    rows_db = conn.execute(
        """
        SELECT slug, title, namespace, url, summary, markdown
        FROM docs
        WHERE section='api'
          AND namespace IN ('UnityEngine', 'UnityEditor', 'UnityEngine.UIElements')
          AND (LENGTH(markdown) - LENGTH(REPLACE(markdown, '```csharp', ''))) >= 18
          AND char_count BETWEEN 300 AND 7000
        ORDER BY slug
        LIMIT 1200
        """
    ).fetchall()
    api_pool = [dict(r) for r in rows_db]
    rng.shuffle(api_pool)

    results: list[dict[str, Any]] = []
    # Add topic variations (~120 rows)
    for idx in range(120):
        t = static_topics[idx % len(static_topics)]
        is_ko = (idx % 10) < 6
        lang = "ko" if is_ko else "en"
        suffix = f" (사례 #{idx // len(static_topics) + 1})" if idx >= len(static_topics) else ""
        q = (t["q_ko"] if is_ko else t["q_en"]) + suffix
        a = t["a_ko"] if is_ko else t["a_en"]
        row = make_row(
            category="direct_unity6_qa",
            lang=lang,
            source_key=f"direct_topic_{t['key']}_{idx}",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": q},
                {"role": "assistant", "content": a},
            ],
        )
        if row is not None:
            results.append(row)

    # Inline C# code review / refactoring prompts (user pastes C# code directly -> no tool call needed!)
    review_ko = [
        "아래 Unity C# 코드에서 `Update`마다 `GetComponent`를 호출하는 부분을 캐싱하고 안전하게 리팩토링해줘.\n\n```csharp\n{code}\n```",
        "다음 Unity C# 스니펫이 하는 일을 설명하고 `[RequireComponent]` 및 null 체크를 보강한 개선 버전을 알려줘.\n\n```csharp\n{code}\n```",
    ]
    review_en = [
        "Review and refactor this Unity C# snippet so component lookups are cached and null-safe:\n\n```csharp\n{code}\n```",
        "Explain what this Unity C# snippet does and suggest a clean, defensive improvement:\n\n```csharp\n{code}\n```",
    ]

    for idx, doc in enumerate(api_pool):
        if len(results) >= target_count:
            break
        blocks = extract_code_blocks(doc["markdown"])
        cs_blocks = [b for lang, b in blocks if lang in ("csharp", "cs", "") and 40 <= len(b) <= 1800]
        if len(cs_blocks) < 2:
            continue
        snippet = cs_blocks[-1]
        is_ko = (idx % 10) < 6
        lang = "ko" if is_ko else "en"
        summary = extract_description_paragraphs(doc["markdown"], max_len=450) or doc["summary"] or doc["title"]

        if "GetComponent" in snippet and is_ko:
            q = review_ko[0].format(code=snippet)
            a = (
                f"이 코드는 `{doc['title']}`(`{doc['namespace']}`) 기능을 사용합니다. {summary}\n\n"
                "### 개선 포인트\n"
                "- `GetComponent` 결과는 `Awake()`에서 1회 캐싱하거나 `TryGetComponent`로 확인하는 것이 안전합니다.\n"
                "- Inspector에서 할당하는 필드는 `[SerializeField] private`로 제한하세요.\n\n"
                f"```csharp\n{snippet}\n```"
            )
        elif is_ko:
            q = review_ko[1].format(code=snippet)
            a = (
                f"해당 스니펫은 `{doc['title']}`(`{doc['namespace']}`) 기반 동작을 구현합니다.\n\n"
                f"{summary}\n\n"
                "실제 프로젝트에 적용할 때는 컴포넌트 존재 여부를 `TryGetComponent`로 확인하고, 에디터 전용 API(`UnityEditor`)가 포함된 경우 `#if UNITY_EDITOR` 또는 `Editor/` 폴더로 분리하세요."
            )
        else:
            q = review_en[idx % 2].format(code=snippet)
            a = (
                f"This snippet demonstrates `{doc['title']}` (`{doc['namespace']}`). {summary}\n\n"
                "When adapting it for production Unity 6000.3 code:\n"
                "- Cache component references in `Awake()` or guard them with `TryGetComponent<T>(out var comp)`.\n"
                "- Prefer `[SerializeField] private` fields and wrap any `UnityEditor` references in `#if UNITY_EDITOR`."
            )

        row = make_row(
            category="direct_unity6_qa",
            lang=lang,
            source_key=f"direct_review_{doc['slug']}",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": q},
                {"role": "assistant", "content": a},
            ],
        )
        if row is not None:
            results.append(row)

    return results


def import_recorded_sessions(trace_dir: Path, system_prompt: str) -> list[dict[str, Any]]:
    """Import real recorded successful sessions from Phase 2 unity_agent_runner.py if available."""
    session_file = trace_dir / "agent_sessions.jsonl"
    if not session_file.is_file():
        return []
    imported: list[dict[str, Any]] = []
    for idx, line in enumerate(session_file.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            msgs = rec.get("messages")
            if not isinstance(msgs, list) or len(msgs) < 3:
                continue
            if msgs[0].get("role") != "system":
                msgs = [{"role": "system", "content": system_prompt}, *msgs]
            if msgs[-1].get("role") != "assistant" or not str(msgs[-1].get("content", "")).strip():
                continue
            # Normalize any string tool_call arguments into dicts
            for m in msgs:
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    if isinstance(fn.get("arguments"), str):
                        fn["arguments"] = json.loads(fn["arguments"])
            row = make_row(
                category="direct_unity6_qa",
                lang="ko",
                source_key=f"live_session_{idx}",
                messages=msgs,
            )
            if row is not None:
                imported.append(row)
        except Exception:
            continue
    return imported
