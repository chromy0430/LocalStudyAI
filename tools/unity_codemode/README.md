# Unity 6000.3 Docs + C# Code Mode MCP Server & Local Gemma 4 Runner

로컬에 인덱싱한 **Unity 6000.3 공식 문서(39,103건)**와 **Unity CLI 1.3+ (`com.unity.pipeline`) C# Code Mode**를 하나의 경량 MCP 서버(9개 도구)로 통합한 브릿지입니다.

---

## 구성 파일

| 파일 | 역할 |
| :--- | :--- |
| `unity_codemode_core.py` | SQLite FTS5 문서 검색, LocalStudyAI 시맨틱 검색, Unity CLI 1.3+ / C# Code Mode 실행 엔진, Phase 3 학습용 트레이스 로거 |
| `unity_codemode_mcp.py` | 공식 Python FastMCP stdio 서버 (9개 도구 + `unity-codemode://guide` 리소스) |
| `unity_agent_runner.py` | 로컬 Ollama(`gemma4:e4b` / 파인튜닝 모델)를 MCP 서버에 연결해 직접 실행하는 에이전트 런타임 |
| `test_unity_codemode_mcp.py` | 실제 MCP stdio 프로토콜 기반 9개 종단간(E2E) 검증 테스트 |
| `mcp_config.example.json` | Antigravity / Codex / Claude Desktop / Cursor MCP 등록용 설정 스니펫 |
| `START_UNITY_AGENT.bat` | 로컬 Gemma 4 Unity 에이전트 원클릭 실행 배치 파일 |

---

## 제공되는 9개 MCP 도구

### 1) Unity 6000.3 문서 조회
1. `unity_docs_search(query, section="all", limit=8)` — 39,103건 공식 문서 1ms급 BM25 전문 검색
2. `unity_docs_get(slug_or_symbol, max_chars=12000)` — API 시그니처·C# 예제 포함 마크다운 원문 조회
3. `unity_docs_class(class_name, filter_text="", limit=60)` — 5,483개 클래스의 멤버 목록 조회
4. `unity_semantic_search(query, count=6, unity_only=True)` — LocalStudyAI `EmbeddingGemma 2` 기반 한국어/영어 의미 검색 (CPU 격리 워커 사용으로 GPU VRAM 비점유)

### 2) Unity 에디터 제어 & C# Code Mode
5. `unity_editor_status(project_path="")` — 실행 중인 Unity Pipeline 에디터, Safe Mode, 콘솔 상태, 로컬 프로젝트 목록 확인
6. `unity_commands_discover(query="", project_path="")` — 에디터가 노출하는 실시간 Pipeline 명령 검색
7. `unity_console_read(project_path="", level="error", since="", limit=50)` — 콘솔 에러/로그 조회 (`console clear` 금지)
8. `unity_csharp_codemode(code, project_path="", mode="eval", entry="", args_json="", dry_run=False, auto_import=True, timeout=60, save_name="")` — **`Assets/` 외부(`AgentScripts/_codemode/`)에 C# 스크립트를 기록하고 도메인 리로드 없이 2초 이내 인메모리 컴파일·실행** (`dry_run=True`로 사전 컴파일 검증 지원)
9. `unity_workflow_action(action, project_path="", params_json="{}")` — `recompile`, `playmode_start/stop/pause`, `test_list/run`, `capture_game/scene`, `auto_tick_on/off`, `method_reload`, `raw_command` 통합 디스패처

---

## 실제 Unity 프로젝트 연결 방법 (1회 설정)

대상 Unity 프로젝트(예: `E:\Unity Projects\SideProject`)에 공식 `com.unity.pipeline` 패키지를 설치하고 에디터를 열면 즉시 조작할 수 있습니다.

```powershell
unity pipeline install --project-path "E:\Unity Projects\SideProject"
# 이후 Unity Editor로 해당 프로젝트를 열면 자동 연결됨
unity status --format json
```

---

## 로컬 Gemma 4(Ollama) 에이전트 실행

Ollama를 켠 뒤(`gemma4:e4b` 또는 향후 Phase 4 파인튜닝 모델 `gemma4-unity` 지정):

```powershell
# 대화형 모드
E:\LocalStudyAI\tools\unity_codemode\START_UNITY_AGENT.bat --model gemma4:e4b --project "E:\Unity Projects\SideProject"

# 단발 실행
E:\LocalStudyAI\tools\unity_codemode\START_UNITY_AGENT.bat --model gemma4:e4b --project "E:\Unity Projects\SideProject" "현재 씬 계층 구조를 C# Code Mode로 조회해서 알려줘"
```

모든 실행 궤적은 자동으로 `E:\LocalStudyAI\work\unity_agent_traces\`(`codemode_traces.jsonl`, `agent_sessions.jsonl`)에 축적되어 Phase 3 Gemma 4 파인튜닝 데이터셋으로 바로 활용할 수 있습니다.
