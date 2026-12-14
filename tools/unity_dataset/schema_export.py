"""Export the live 9-tool MCP schema & SYSTEM_PROMPT from Phase 2 unity_codemode."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

CODEMODE_DIR = Path(r"E:\LocalStudyAI\tools\unity_codemode")
if str(CODEMODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODEMODE_DIR))

import unity_agent_runner as runner  # noqa: E402
import unity_codemode_mcp as srv  # noqa: E402


async def _fetch_tools() -> list[dict[str, Any]]:
    mcp_tools = await srv.mcp.list_tools()
    return runner.mcp_tools_to_ollama(mcp_tools)


def export_schemas(out_dir: Path) -> tuple[str, list[dict[str, Any]]]:
    """Write tools_schema.json and system_prompt.txt atomically and return them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tools = asyncio.run(_fetch_tools())
    system_prompt = runner.SYSTEM_PROMPT.strip()

    tmp_tools = out_dir / "tools_schema.json.tmp"
    tmp_tools.write_text(json.dumps(tools, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_tools, out_dir / "tools_schema.json")

    tmp_sys = out_dir / "system_prompt.txt.tmp"
    tmp_sys.write_text(system_prompt + "\n", encoding="utf-8")
    os.replace(tmp_sys, out_dir / "system_prompt.txt")

    return system_prompt, tools


if __name__ == "__main__":
    default_out = Path(r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3")
    sp, ts = export_schemas(default_out)
    print(f"Exported {len(ts)} tools and {len(sp)} char system prompt to {default_out}")
