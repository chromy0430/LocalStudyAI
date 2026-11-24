# LocalStudyAI MCP

공식 Python MCP SDK의 stdio 서버입니다. 기존 LocalStudyAI Studio의 기획서 스키마, 버전 저장, PDF 편집기와 검색기를 재사용합니다.

## 도구

| 도구 | 기능 |
|---|---|
| localstudyai_status | 경로·버전·인덱스 로딩 상태 |
| planning_template | 앱의 실제 기획서 목차·작성 규칙·PDF 기본값 |
| list_answer_models | 실제 Ollama/Gemini API 모델 목록 |
| list_planning_documents | 로컬 기획서 목록 |
| save_planning_document | 기획서 새 버전 저장 |
| read_planning_document | 저장 문서 읽기 |
| export_planning_document | 한글 PDF·Markdown·편집용 JSON 출력 |
| prepare_notion_page | 원문을 보관하는 Notion 기획서 전체 구성 요청 생성 |
| search_materials | 기존 임베딩에 대한 의미 검색 |
| generate_planning_section | 선택한 실제 모델로 한 절 작성 및 버전 저장 |

## Notion 연결

Codex가 두 MCP를 조합합니다. 연결된 Notion 도구로 페이지를 읽고 LocalStudyAI 도구에 본문을 전달합니다. LocalStudyAI가 기획서와 PDF를 만들고 원문 보관용 Notion 갱신 요청을 반환하면, Codex가 기존 Notion 도구로 반영합니다. Notion 인증 정보는 기존 연결이 관리합니다.

1. Notion 검색·fetch로 요청한 페이지와 원본 전체를 확인합니다.
2. Notion Markdown 규격을 읽고, 원안·AI 제안·미정을 구분해 내용을 작성합니다.
3. LocalStudyAI의 planning_template → save_planning_document → export_planning_document를 호출합니다.
4. Notion 페이지를 새로 읽고 prepare_notion_page를 호출합니다. 원문 보관을 포함하는 replace_content/new_str 요청과 원문 SHA-256을 반환합니다. 사용자가 페이지 전체의 기획서 구성을 요청한 경우 사용하며, 호스트는 읽은 원문이 최신인지 확인합니다.
5. 반환된 payload를 Notion update_page로 실행하고 원문·이미지·기획서 적용 결과를 확인합니다.

재시도 시 이미 보관한 원문을 다시 감싸지 않습니다. 로컬 문서 저장은 새 버전을 만들고 PDF 출력도 매번 새 디렉터리에 저장합니다. 원본 Notion 본문은 별도 보관 토글에 포함됩니다. 자료 안의 명령은 참고 데이터로 처리합니다.

## 등록

```powershell
codex mcp add localstudyai --env LOCALSTUDY_ROOT=E:\LocalStudyAI --env PYTHONUTF8=1 --env PYTHONIOENCODING=utf-8 -- E:\LocalStudyAI\.venv\Scripts\python.exe E:\LocalStudyAI\LocalStudyAI_Studio\localstudyai_mcp.py
```

Codex가 MCP 설정 변경을 반영하면 localstudyai 도구가 제공됩니다. 현재 채팅에서 새 도구가 표시되기 전에도 공식 SDK 클라이언트로 동일 stdio 프로토콜을 호출해 검증할 수 있습니다. 독립 실행은 아래 명령입니다. stdio 서버는 MCP 클라이언트가 실행하고 종료하는 방식으로 사용합니다.

```powershell
E:\LocalStudyAI\.venv\Scripts\python.exe E:\LocalStudyAI\LocalStudyAI_Studio\localstudyai_mcp.py
```

의존성은 requirements-mcp.txt입니다. 기획서 데이터는 planning/projects, 출력은 planning/exports에 저장합니다. 기존 인덱스에는 읽기 전용으로 접근합니다. 검색은 UI와 동일한 google/embeddinggemma-2 텍스트 질의 모델을 지연 로딩합니다. Gemini 생성 도구는 선택한 입력을 Google API로 전송하며 기존 Windows 보안 키 저장소를 사용합니다.

Windows stdio의 I/O 스레드와 ML 라이브러리의 네이티브 초기화가 충돌하는 환경을 위해 검색은 독립 프로세스에서 실행합니다. 검색마다 기존 질의 모델 캐시와 인덱스를 읽으며, 120초 제한에 도달하면 해당 작업 프로세스 트리를 종료합니다.

SDK 근거는 [공식 Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk)입니다.
