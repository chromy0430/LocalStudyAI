"""Standalone Local Gemma 4 (Ollama) <-> Unity Code Mode MCP Agent Runner.

Connects any local Ollama tool-calling model (e.g., gemma4:e4b, gemma4:e2b, or a Phase-4
fine-tuned gemma4-unity model) directly to `unity_codemode_mcp.py` over official MCP stdio.

Features:
  - Dynamic MCP tool discovery -> Ollama /api/chat tool schema conversion
  - Automatic multi-turn Docs -> C# Code Mode -> Console verification loop
  - Optional interactive REPL or single-prompt execution
  - Records full tool-use trajectories to JSONL for Phase 3/4 Gemma 4 fine-tuning
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
MCP_SERVER_SCRIPT = HERE / "unity_codemode_mcp.py"
LOCALSTUDY_ROOT = Path(os.environ.get("LOCALSTUDY_ROOT", r"E:\LocalStudyAI")).resolve()
TRACE_DIR = Path(
    os.environ.get(
        "UNITY_CODEMODE_TRACE_DIR",
        str(LOCALSTUDY_ROOT / "work" / "unity_agent_traces"),
    )
).resolve()

SYSTEM_PROMPT = """You are a Unity 6000.3 game development and live Editor automation agent powered by local Unity Documentation and C# Code Mode.

Rules:
1. NEVER guess Unity 6000.3 APIs. Always check with `unity_docs_search`, `unity_docs_class`, `unity_docs_get`, or `unity_semantic_search` first.
2. Before modifying a Unity Editor scene or project, check `unity_editor_status`.
3. Use `unity_csharp_codemode` to inspect or manipulate the Unity Editor with clean, minimal C# scripts (written outside Assets/ with zero domain reload). For complex edits, run `dry_run=True` first.
4. After executing C# or changing scripts, inspect `new_console_errors` or call `unity_console_read` to verify zero errors.
5. Keep answers concise, cite exact Unity 6000.3 doc slugs/URLs you consulted, and report exact execution outcomes.
"""


def ollama_chat(
    base_url: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    *,
    temperature: float = 0.2,
    num_ctx: int = 16384,
    timeout: int = 180,
) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/api/chat"
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_ctx": num_ctx,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Ollama 서버({base_url})에 연결할 수 없습니다. Ollama 앱을 실행하거나 `ollama serve`를 켜세요. 상세: {exc}"
        ) from exc


def mcp_tools_to_ollama(mcp_tools: list[Any]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for t in mcp_tools:
        schema = getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": (t.description or "").strip(),
                    "parameters": schema,
                },
            }
        )
    return converted


def _extract_mcp_text(result: Any, max_chars: int = 14000) -> str:
    parts: list[str] = []
    for item in getattr(result, "content", []) or []:
        txt = getattr(item, "text", None)
        if txt is not None:
            parts.append(txt)
        else:
            parts.append(str(item))
    joined = "\n".join(parts)
    if len(joined) > max_chars:
        joined = joined[:max_chars] + f"\n... [truncated {len(joined) - max_chars:,} chars]"
    return joined


def _save_session_trace(model: str, project_path: str, messages: list[dict[str, Any]]) -> None:
    try:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        out = TRACE_DIR / "agent_sessions.jsonl"
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model": model,
            "project_path": project_path,
            "messages": messages,
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


async def run_turn(
    session: ClientSession,
    ollama_tools: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    *,
    base_url: str,
    model: str,
    max_tool_steps: int,
    num_ctx: int,
    verbose: bool,
) -> str:
    for step in range(1, max_tool_steps + 1):
        resp = ollama_chat(base_url, model, messages, ollama_tools, num_ctx=num_ctx)
        msg = resp.get("message") or {}
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return str(msg.get("content") or "").strip()

        for call in tool_calls:
            fn = call.get("function") or {}
            name = fn.get("name", "")
            raw_args = fn.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    raw_args = {}
            if verbose:
                preview = json.dumps(raw_args, ensure_ascii=False)[:220]
                print(f"  [tool #{step}] {name}({preview})", flush=True)
            try:
                mcp_res = await session.call_tool(name, raw_args)
                tool_text = _extract_mcp_text(mcp_res)
            except Exception as exc:
                tool_text = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
            messages.append({"role": "tool", "tool_name": name, "content": tool_text})

    return "최대 도구 호출 횟수에 도달했습니다. 질문을 나누어 다시 요청해 주세요."


async def run_agent(args: argparse.Namespace) -> None:
    env = {**os.environ, "PYTHONUTF8": "1"}
    if args.project:
        env["UNITY_PROJECT_PATH"] = str(Path(args.project).resolve())

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(MCP_SERVER_SCRIPT)],
        env=env,
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            listed = await session.list_tools()
            ollama_tools = mcp_tools_to_ollama(listed.tools)
            print(
                f"Connected to unity-codemode MCP ({len(ollama_tools)} tools) | Ollama model={args.model}",
                flush=True,
            )

            sys_prompt = SYSTEM_PROMPT
            if args.project:
                sys_prompt += f"\nDefault target Unity project path: {Path(args.project).resolve()}\n"

            messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]

            if args.prompt:
                messages.append({"role": "user", "content": args.prompt})
                answer = await run_turn(
                    session,
                    ollama_tools,
                    messages,
                    base_url=args.ollama_url,
                    model=args.model,
                    max_tool_steps=args.max_steps,
                    num_ctx=args.num_ctx,
                    verbose=not args.quiet,
                )
                print("\n" + answer)
                if not args.no_trace:
                    _save_session_trace(args.model, args.project or "", messages)
                return

            print("Interactive Unity Code Mode Agent (type 'exit' or 'quit' to end).\n", flush=True)
            while True:
                try:
                    user_text = input("You> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not user_text:
                    continue
                if user_text.lower() in {"exit", "quit", "/exit", "/quit"}:
                    break
                messages.append({"role": "user", "content": user_text})
                try:
                    answer = await run_turn(
                        session,
                        ollama_tools,
                        messages,
                        base_url=args.ollama_url,
                        model=args.model,
                        max_tool_steps=args.max_steps,
                        num_ctx=args.num_ctx,
                        verbose=not args.quiet,
                    )
                    print(f"\nAgent> {answer}\n", flush=True)
                except Exception as exc:
                    print(f"\n[ERROR] {exc}\n", flush=True)

            if not args.no_trace and len(messages) > 1:
                _save_session_trace(args.model, args.project or "", messages)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Gemma 4 (Ollama) Unity Code Mode MCP Agent")
    parser.add_argument("prompt", nargs="?", default="", help="Single prompt (omit for interactive REPL)")
    parser.add_argument("--model", default=os.environ.get("UNITY_AGENT_MODEL", "gemma4:e4b"))
    parser.add_argument("--ollama-url", default=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))
    parser.add_argument("--project", default=os.environ.get("UNITY_PROJECT_PATH", ""), help="Target Unity project path")
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--num-ctx", type=int, default=16384)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--no-trace", action="store_true")
    args = parser.parse_args()
    asyncio.run(run_agent(args))


if __name__ == "__main__":
    main()
