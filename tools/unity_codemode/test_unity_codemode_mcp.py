"""End-to-end MCP stdio protocol test suite for unity_codemode_mcp.py."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
SERVER = HERE / "unity_codemode_mcp.py"

EXPECTED_TOOLS = {
    "unity_docs_search",
    "unity_docs_get",
    "unity_docs_class",
    "unity_semantic_search",
    "unity_editor_status",
    "unity_commands_discover",
    "unity_console_read",
    "unity_csharp_codemode",
    "unity_workflow_action",
}


def parse_json_result(res) -> dict:
    texts = [getattr(c, "text", "") for c in (res.content or [])]
    raw = "\n".join(texts).strip()
    return json.loads(raw)


async def run_tests() -> None:
    with tempfile.TemporaryDirectory(prefix="unity_codemode_test_") as tmp_dir:
        tmp_trace = Path(tmp_dir) / "traces"
        tmp_proj = Path(tmp_dir) / "FakeUnityProject"
        tmp_proj.mkdir()

        env = {
            **os.environ,
            "PYTHONUTF8": "1",
            "UNITY_CODEMODE_TRACE_DIR": str(tmp_trace),
        }
        params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=env)

        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                # 1. Tools & resource discovery
                tools_resp = await session.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                assert tool_names == EXPECTED_TOOLS, f"Mismatch: {tool_names ^ EXPECTED_TOOLS}"
                print(f"[PASS] 1. MCP list_tools: {len(tool_names)} tools registered cleanly")

                res_resp = await session.list_resources()
                uris = [str(r.uri) for r in res_resp.resources]
                assert "unity-codemode://guide" in uris, f"Missing guide resource: {uris}"
                guide = await session.read_resource("unity-codemode://guide")
                assert "SceneBuilder" in guide.contents[0].text
                print("[PASS] 2. MCP resource unity-codemode://guide readable")

                # 2. FTS5 search including special characters
                s1 = parse_json_result(
                    await session.call_tool(
                        "unity_docs_search",
                        {"query": "Rigidbody.AddForce(Vector3)", "section": "api", "limit": 5},
                    )
                )
                assert s1["count"] > 0, f"No results: {s1}"
                assert any("Rigidbody" in r["slug"] for r in s1["results"])
                print(f"[PASS] 3. unity_docs_search (sanitizer + FTS5): {s1['count']} hits in {s1['elapsed_ms']} ms")

                # 3. Exact doc fetch + fallback suggestions
                g1 = parse_json_result(await session.call_tool("unity_docs_get", {"slug_or_symbol": "Rigidbody.AddForce"}))
                assert g1["found"] is True and "AddForce" in g1["markdown"]
                g2 = parse_json_result(await session.call_tool("unity_docs_get", {"slug_or_symbol": "NonExistentUnityApiXyz"}))
                assert g2["found"] is False and "suggestions" in g2
                print(f"[PASS] 4. unity_docs_get: exact={g1['slug']} ({g1['char_count']} chars), missing fallback OK")

                # 4. Class member listing
                c1 = parse_json_result(
                    await session.call_tool("unity_docs_class", {"class_name": "Rigidbody", "filter_text": "Force", "limit": 20})
                )
                assert c1["count"] >= 3
                assert any(m["member_name"] == "AddForce" for m in c1["members"])
                print(f"[PASS] 5. unity_docs_class('Rigidbody', filter='Force'): {c1['count']} members")

                # 5. Multilingual semantic search via LocalStudyAI isolated CPU worker
                sem = parse_json_result(
                    await session.call_tool(
                        "unity_semantic_search",
                        {"query": "Unity 6 URP RenderGraph 커스텀 렌더 패스 작성 방법", "count": 3, "unity_only": True},
                    )
                )
                assert sem["count"] >= 1, f"Semantic search empty: {sem}"
                top_file = sem["results"][0]["file"]
                assert "unity_docs/6000.3" in top_file, f"Unexpected top file: {top_file}"
                print(f"[PASS] 6. unity_semantic_search (Korean -> Unity 6000.3): top={top_file} ({sem['elapsed_ms']} ms)")

                # 6. Editor status & command discovery
                st = parse_json_result(await session.call_tool("unity_editor_status", {}))
                assert "connected" in st and "local_projects" in st
                print(
                    f"[PASS] 7. unity_editor_status: connected={st['connected']}, "
                    f"local_projects={[p['name'] for p in st['local_projects']]}"
                )

                disc = parse_json_result(await session.call_tool("unity_commands_discover", {"query": "playmode"}))
                assert "exit_code" in disc
                print(f"[PASS] 8. unity_commands_discover('playmode'): ok={disc['ok']}, exit_code={disc['exit_code']}")

                # 7. C# Code Mode script write + graceful disconnected check + trace logging
                cm = parse_json_result(
                    await session.call_tool(
                        "unity_csharp_codemode",
                        {
                            "code": "using UnityEngine;\nreturn Application.unityVersion;",
                            "project_path": str(tmp_proj),
                            "mode": "eval",
                            "dry_run": True,
                            "save_name": "smoke_check",
                        },
                    )
                )
                expected_cs = tmp_proj / "AgentScripts" / "_codemode" / "smoke_check.cs"
                assert expected_cs.is_file(), f"Code Mode script not written outside Assets/: {cm}"
                trace_file = tmp_trace / "codemode_traces.jsonl"
                assert trace_file.is_file() and trace_file.stat().st_size > 0
                print(f"[PASS] 9. unity_csharp_codemode: wrote {cm['relative_script_path']} & trace JSONL cleanly")

                print("\nALL 9 END-TO-END MCP PROTOCOL TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(run_tests())
