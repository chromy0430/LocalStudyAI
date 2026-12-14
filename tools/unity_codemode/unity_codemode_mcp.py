"""Unity 6000.3 Docs + C# Code Mode MCP Server (stdio).

Exposes 9 focused, low-context-overhead MCP tools designed specifically for both:
  - Frontier MCP hosts (Antigravity, Codex, Claude Desktop, Cursor, VS Code)
  - Small local reasoning models (Gemma 4 E2B / E4B / 12B / 31B via Ollama)

Instead of flooding model context with ~180 Unity Editor JSON tool schemas,
agents search exact Unity 6000.3 documentation locally (1ms FTS5 + semantic RAG)
and execute multi-step Unity Editor operations in-memory using C# Code Mode
(zero domain reload via `unity command script eval/run`).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Literal

# Ensure local modules resolve cleanly regardless of cwd
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from mcp.server.fastmcp import FastMCP  # noqa: E402
from mcp.types import ToolAnnotations  # noqa: E402
import unity_codemode_core as core  # noqa: E402

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
EXEC = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)

mcp = FastMCP(
    "unity-codemode",
    instructions="""Unity 6000.3 Local Documentation + C# Code Mode MCP server.
Workflow for Unity tasks:
1. Verify APIs first using `unity_docs_search`, `unity_docs_class`, `unity_docs_get` (exact Unity 6000.3 docs, 1ms)
   or `unity_semantic_search` (Korean/English semantic search via LocalStudyAI).
2. Check live Editor connection with `unity_editor_status`.
3. For Editor manipulation (creating GameObjects, scenes, prefabs, wiring components, querying state),
   prefer `unity_csharp_codemode` (writes C# outside Assets/ and compiles in-memory in <2s with zero domain reload).
   Use `dry_run=True` first to verify compilation before mutating complex scenes.
4. After edits, verify zero errors with `unity_console_read` and `unity_workflow_action(action='recompile'|'test_run')`.
Read `unity-codemode://guide` for C# Code Mode templates.""",
    log_level="WARNING",
)


@mcp.resource("unity-codemode://guide", mime_type="text/markdown")
def codemode_guide() -> str:
    return """# Unity 6000.3 C# Code Mode Guide

## Pattern 1: Quick inspection or one-shot scene edit (`mode="eval"`)
```csharp
using UnityEngine;
using UnityEditor;

var go = new GameObject("Player");
var rb = go.AddComponent<Rigidbody>();
rb.mass = 2.0f;
return new { name = go.name, instanceId = go.GetInstanceID(), mass = rb.mass };
```

## Pattern 2: Reusable multi-step scene/prefab builder (`mode="run"`, `entry="SceneBuilder.Build"`)
```csharp
using UnityEngine;
using UnityEditor;
using UnityEditor.SceneManagement;

public static class SceneBuilder
{
    public static string Build()
    {
        var root = new GameObject("LevelRoot");
        var floor = GameObject.CreatePrimitive(PrimitiveType.Plane);
        floor.name = "Floor";
        floor.transform.SetParent(root.transform);
        EditorSceneManager.MarkSceneDirty(EditorSceneManager.GetActiveScene());
        return $"Created {root.name} with {root.transform.childCount} child(ren)";
    }
}
```

## Safety Rules
- Always verify unfamiliar Unity 6000.3 APIs with `unity_docs_get` / `unity_docs_search` before coding.
- Use `dry_run=True` for complex scripts to check compilation before mutating the active scene.
- Scripts are automatically written under `<project>/AgentScripts/_codemode/` (outside `Assets/`) so Unity never triggers a slow domain reload.
- Always check `unity_console_read` after changes.
"""


@mcp.tool(annotations=READ)
def unity_docs_search(
    query: str,
    section: Literal["all", "manual", "api"] = "all",
    limit: int = 8,
) -> dict:
    """Fast (~1ms) local BM25 full-text search across all 39,103 official Unity 6000.3 Manual & Scripting API docs."""
    return core.docs_search(query, section=section, limit=limit)


@mcp.tool(annotations=READ)
def unity_docs_get(slug_or_symbol: str, max_chars: int = 12000) -> dict:
    """Read full clean Markdown (signatures, parameters, C# examples) for a Unity 6000.3 symbol or slug (e.g. 'Rigidbody.AddForce', 'Manual/urp/render-graph-write-render-pass')."""
    return core.docs_get(slug_or_symbol, max_chars=max_chars)


@mcp.tool(annotations=READ)
def unity_docs_class(class_name: str, filter_text: str = "", limit: int = 60) -> dict:
    """List overview and all properties/methods/events of a Unity 6000.3 Scripting API class (5,483 classes indexed)."""
    return core.docs_class_members(class_name, filter_text=filter_text, limit=limit)


@mcp.tool(annotations=READ)
def unity_semantic_search(query: str, count: int = 6, unity_only: bool = True) -> dict:
    """Multilingual (Korean & English) semantic vector search via LocalStudyAI EmbeddingGemma 2 index. Set unity_only=False to also search your PDFs/code in LocalStudyAI."""
    return core.semantic_search_localstudyai(query, count=count, unity_only=unity_only)


@mcp.tool(annotations=READ)
def unity_editor_status(project_path: str = "") -> dict:
    """Inspect connected running Unity Editors (com.unity.pipeline), Safe Mode / compile state, console status, and available local Unity projects."""
    return core.editor_status(project_path=project_path)


@mcp.tool(annotations=READ)
def unity_commands_discover(query: str = "", project_path: str = "") -> dict:
    """Discover live Unity Editor Pipeline commands and CLI capabilities matching a search term (e.g. 'scene', 'capture', 'playmode')."""
    return core.commands_discover(query=query, project_path=project_path)


@mcp.tool(annotations=READ)
def unity_console_read(
    project_path: str = "",
    level: Literal["error", "warning", "log", "all"] = "error",
    since: str = "",
    limit: int = 50,
) -> dict:
    """Read Unity Editor console status and log/error entries without clearing the user's console."""
    return core.console_read(project_path=project_path, level=level, since=since, limit=limit)


@mcp.tool(annotations=EXEC)
def unity_csharp_codemode(
    code: str,
    project_path: str = "",
    mode: Literal["eval", "run"] = "eval",
    entry: str = "",
    args_json: str = "",
    dry_run: bool = False,
    auto_import: bool = True,
    timeout: int = 60,
    save_name: str = "",
) -> dict:
    """Execute C# directly inside the running Unity Editor with zero domain reload (writes script outside Assets/ and compiles in-memory via com.unity.pipeline). Use mode='eval' for scripts or mode='run' with entry='Class.Method' for builders."""
    return core.csharp_codemode(
        code,
        project_path=project_path,
        mode=mode,
        entry=entry,
        args_json=args_json,
        dry_run=dry_run,
        auto_import=auto_import,
        timeout=timeout,
        save_name=save_name,
    )


@mcp.tool(annotations=WRITE)
def unity_workflow_action(
    action: Literal[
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
    ],
    project_path: str = "",
    params_json: str = "{}",
) -> dict:
    """Run a high-level Unity Editor lifecycle or verification workflow (recompile+poll, Play Mode, tests, view capture, live method reload, or any discovered raw Pipeline command)."""
    return core.workflow_action(action, project_path=project_path, params_json=params_json)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    mcp.run(transport="stdio")
