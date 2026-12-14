# LocalStudyAI Office — PPT 자동화 개발 상세명세서

**문서 ID:** LSA-OFFICE-PPT-SPEC-001  
**버전:** v0.3 / 코드베이스·COM 동작 재검증 반영본  
**작성일:** 2026-12-10  
**상태:** 구현 승인 대기 / 실제 코드 변경 없음  

---

## 00. 변경 요약 (v0.2 정정 및 v0.1 → v0.3 전체 보완 내역)

### A. v0.2 설계 오류 정정 (재검증 반영)
| ID | 대상 섹션 | v0.2의 오류 (실제 동작 불일치) | v0.3 수정 설계 |
| :--- | :--- | :--- | :--- |
| **A1** | §11, NFR-06, T13 | PowerPoint COM이 독립 인스턴스를 생성해 기존 창과 간섭하지 않는다고 서술했으나, **PowerPoint는 단일 인스턴스 COM 서버**이므로 `Dispatch`/`DispatchEx` 모두 기존 `POWERPNT.EXE`에 연결되며 워커가 `Quit()` 호출 시 **사용자 작업 창까지 종료**됨 | 워커 실행 전 PowerPoint 기존 실행 여부를 기록하고, 이미 실행 중이면 `Quit()` 호출 금지. `Presentations.Open(ReadOnly=True, Untitled=True, WithWindow=False)`로 연 자신의 프레젠테이션만 `Close()`. 사용자 활성 창 존재 시 동작 정책(`allow_headless_doc` / `defer`) 설정 |
| **A2** | §11, NFR-06 | `terminate_process_tree(pid)`로 고아 `POWERPNT.EXE`가 정리된다고 서술했으나, COM 실행 `POWERPNT.EXE`의 부모는 **DCOM(`svchost.exe`)** 이므로 워커 트리 종료만으로는 PowerPoint가 남음 | 2단계 정리: ① 워커 프로세스 트리 종료, ② 실행 전 `pre_pids`와 비교해 **워커가 새로 띄운 PID(`current_pids - pre_pids`)만** 종료. 사용자 기존 `POWERPNT.EXE` PID는 절대 종료 금지 |
| **A3** | §06, §07, NFR-04, T09 | `workspace_id` 경계 필터를 전제로 했으나, 실제 Core(`web_search.py`)에는 워크스페이스 개념이 없고 `source` 단일 파일 1개만 필터 가능함 | MVP는 **단일 워크스페이스(`default`)** 로 명시하고, 프로젝트별 허용 원본 목록(**`allowed_sources`**)으로 후보 풀 확장 후 교차 필터링(또는 `retrieve(..., sources=...)` 확장) |
| **A4** | §02, §06, §08 | `providers.py` 재사용만으로 JSON `DeckIR`을 생성하려 했으나, 현재 `stream_answer()`는 **스트리밍 텍스트 전용**이며 JSON 스키마 강제가 없음 | `providers.py`에 비스트리밍 **`structured_answer(schema)`** 신설(`Ollama format=<JSON Schema>` + `think=False`, `Gemini response_json_schema`)을 `P0-0` 선행 과제로 편입 |

### B. v0.1 → v0.3 아키텍처 · 검수 · 운영 보강 요약
| 구분 | 항목 | 주요 개선 내용 |
| :--- | :--- | :--- |
| **고침** | API 경로·인증 가드 | `/office/*` → **`/api/office/*`** 로 통일해 `web_api.py`의 `guard_middleware`(`LOCALSTUDY_AUTH_TOKEN` HMAC 세션·Bearer 인증) 적용 및 SPA `/{path:path}` 비충돌 |
| **고침** | 기술 스택·실측 반영 | 미설치된 FastAPI·LibreOffice 대신 **Starlette + Uvicorn**, **Windows PowerPoint COM + `win32com` + `PyMuPDF`** 확정; `python-pptx`, `lxml`, `openpyxl`, `fonttools`, `pytest` 설치 분리 |
| **고침** | `DeckIR` 및 API CRUD | 루트 `DeckIR` + `datasets` + `SlideIR` + `locked_shape_ids` + `min_font_pt` 계약 완비 및 목록·데이터셋·리비전 상세·전후 미리보기·재개 API 추가 |
| **보강** | 백그라운드 실행기·재개 (`B1`) | 장시간 작업·서버 재시작 대응 **`OfficeJobRunner`** 도입, 시작 시 잔존 `RUNNING` 작업을 **`INTERRUPTED`** 로 전환해 체크포인트 기반 재개(`POST .../resume`) |
| **보강** | 넘침 실측·Autofit·유출 차단 (`B2`–`B4`, `B8`) | PDF 단독 판정 한계를 보완해 **COM `TextFrame2.TextRange.BoundWidth/BoundHeight`** 1차 실측 + **PyMuPDF `get_fonts`/`get_text`** 2차 검증; 생성 슬롯 `Autofit` 해제; **`Q09` 6대 유출 경로**(`docProps/thumbnail.jpeg`, `app.xml`, `comments`, 차트 숨김 시트, 미참조 미디어, `customXml`) 제거 및 **`Q10` 접근성(명도 대비·`alt_text`·읽기 순서)** 추가 |
| **보강** | 용량·메모리·성능·픽스처 (`B5`–`B7`, `B9`, `B10`) | `200 MB` 스트리밍 업로드 + ZIP 한도(`2,000`개/`600 MB`/`30:1`), `EmbeddingGemma 2` 비전 타워 `index_lock` 별도 워커 분리, `NFR-07` 성능 목표, 공개 가능한 **합성 테스트 덱(`tests/fixtures/office/`)** 분리, 내보내기 폰트 포함(`EmbedTrueTypeFonts`) 옵션 추가 |

---

## 01. 목적, 범위 및 현재 환경 전제

### 목표
기존 발표자료의 디자인과 회사의 지식·사업 자료를 재사용하여, 발표 목적에 적합한 편집 가능한 PPTX를 자동으로 생성한다. 단순 텍스트 요약이 아니라 근거 검색, 발표 구성, 디자인 선택, 제작, 결정적·시각 검수, 사용자 승인까지 연결한다. 브랜드 일관성과 전달력을 동시에 높이고 획일적인 카드·아이콘·추상적 문구 등 AI Slop을 줄인다.

### 입력과 산출물
| 구분 | 내용 |
| :--- | :--- |
| **필수 입력** | 발표 목적, 대상, 발표 시간 또는 목표 장수, 승인된 참고 PPTX 1개 이상, 내용 근거 문서(또는 등록된 LocalStudyAI 인덱스 · 기존 기획서) |
| **선택 입력** | 공고/RFP, 평가 항목, 회사 디자인 가이드, `XLSX`/`CSV` 표·예산 데이터, 기존 발표 대본, 사용자 디자인 지시 |
| **필수 출력** | 편집 가능한 PPTX, 슬라이드별 근거 목록(JSON), 정적·시각 품질 검수 결과, 렌더 미리보기 |
| **선택 출력** | 발표 대본(슬라이드 노트), PDF, 변경 이력, 미확인 사항(`UNVERIFIED`) 목록, 폰트 임베딩 옵션(`embed_fonts`) |

### 범위 구분
| 구분 | 포함 범위 |
| :--- | :--- |
| **MVP (P0)** | 스트리밍 PPTX 등록 및 구조 분석, 스타일 프로필 승인·잠금, 단일 기준 덱 재사용, `allowed_sources` 근거 검색, `structured_answer` 3단계 분할 생성, `Planning` GDD 시드 연동, `OfficeJobRunner` + `INTERRUPTED` 복구, COM `TextFrame2` + PyMuPDF 검수, `Q01`~`Q10` 정적 QA, React 3단 검토 UI |
| **V1 (P1)** | `EmbeddingGemma 2` 비전 워커(`index_lock` 직렬화) 활성화, `XLSX`/`CSV` 예산·표 정밀 검증, 시각 AI Critic, 다중 디자인 라이브러리, 부분 재생성, 승인 수정 피드백 학습, 발표 노트 |
| **V2 (P2)** | 다중 브랜드·부서별 워크스페이스 격리, 외부 AI/MCP 확장, 신규 레이아웃 합성, HWP/HWPX 등 추가 입력, 사업계획서·제안서·전자책(`BookForge`) 워크플로 공통화 |
| **제외** | 자동 제출/발송, 미확인 수치 자동 발명, 모든 애니메이션·SmartArt 완전 편집 보장, 초기부터 모델 파인튜닝 |

### 현재 코드베이스 및 환경 확인 결과 (2026-12-10 실측)
- **웹 서버·보안 경계:** `LocalStudyAI_Studio/studio_web.py` + `studio_core/web_api.py` 기반 **단일 포트(`127.0.0.1:8501`) Starlette/Uvicorn** 서버. `LOCALSTUDY_AUTH_TOKEN` 설정 시 `guard_middleware`가 `/api/auth/*`·`/api/studio/health`를 제외한 **`/api/*` 전 경로**에 HMAC-SHA256 HttpOnly 쿠키(`lsa_session`)·Bearer 인증을 강제한다.
- **프론트엔드 및 의존성:** `frontend/package.json` 기준 React `19.3.1` + Vite `8.3.8` (`Gallery Stone & Archival Cobalt`, `Pretendard` + `JetBrains Mono`, `React.lazy` + `LazyToolView`). 단, 미사용 레거시 `@astryxdesign/*` 8종 및 여분 `@fontsource/*` 패키지가 남아 있어 Office 탭 통합 시 정리 여부를 결정(`D09`)한다.
- **로컬 AI · 임베더 · 검색:** `google/embeddinggemma-2` (740M 멀티모달) 가중치가 로컬 캐시에 존재하나, 현재 `web_search.py`는 **텍스트 전용(`vision_config=None`) CPU 모드**로 로드한다. 따라서 슬라이드 이미지 임베딩(V1) 시에는 `index_lock`으로 보호된 별도 워커 프로세스에서 비전 타워를 로드해 `studio_indexer.py` 및 VLM과 VRAM 경합을 피한다. 답변 엔진은 Ollama(`Qwen3-VL`, `Gemma 4`, `num_ctx=8192`) 및 Gemini API(`keyring`)를 사용하며, JSON 스키마 강제를 위해 `providers.py`에 `structured_answer()` 추가가 필요하다.
- **문서·렌더·검증:** `PyMuPDF(fitz)`, `Pillow`, `ReportLab`, `jsonschema`, `win32com`, `psutil`, `Microsoft PowerPoint (Office16\POWERPNT.EXE)`, `Typst 0.14.2` 설치 완료. (`python-pptx`, `lxml`, `openpyxl`, `fonttools`, `pytest` 설치 필요; `FastAPI` 및 `LibreOffice soffice` 미설치)

---

## 02. 전체 아키텍처, `OfficeJobRunner` 및 Core 연동 매핑

### 모듈 배치 (단일 포트 · 워커 분리 구조)
```text
┌─────────────────────────────────────────────────────────────────────────┐
│ LocalStudyAI Core (읽기 전용 · 전역 인덱스 + structured_answer 확장)    │
│  web_search / search / providers(+structured_answer) / planning / http  │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ SearchPort(allowed_sources) / ModelPort / SeedPort
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ Office Orchestrator (office_core/ · Starlette /api/office/*)            │
│  ├── Office Store: office_data/office.sqlite3 (WAL) + blobs/ (<sha256>) │
│  └── OfficeJobRunner (단일 순차 백그라운드 실행기 · INTERRUPTED 복구)     │
│       ├─ 1. Streaming Ingest    (200MB 분할 저장 · PPTX/OOXML · XLSX)   │
│       ├─ 2. Design & Retrieval  (프로필 · 잠금 · 5요소 후보 랭킹)        │
│       ├─ 3. Content Planner     (Hybrid RRF allowlist · Claim/Dataset)  │
│       ├─ 4. 3-Stage DeckIR Builder & Compiler (Autofit 해제·OOXML 복제) │
│       ├─ 5. Single-Instance COM Render + TextFrame2 & PyMuPDF QA        │
│       └─ 6. Review / Revision / Export (3-Pane React UI · 심층 스크러빙) │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ index_lock(OFFICE_COM_LOCK) 직렬화
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ Isolated Subprocesses                                                   │
│  • office_render_worker.py  (STA PowerPoint COM · pre_pids 델타 정리)   │
│  • office_vision_worker.py  (V1: EmbeddingGemma 2 이미지 벡터 · 별도 로드) │
└─────────────────────────────────────────────────────────────────────────┘
```

### 백그라운드 작업 실행기 (`OfficeJobRunner`) 및 재시작 복구
- PPTX 분석·분할 생성·COM 렌더링은 수 분이 걸리므로 HTTP 요청 스레드풀(`run_in_threadpool`)을 직접 점유하지 않는다.
- 웹 서버 기동 시 **`OfficeJobRunner`** (단일 순차 워커 스레드 또는 전용 서브프로세스)를 시작해 `jobs` 테이블의 대기 작업을 처리한다.
- 서버 재시작·강제 종료 후 다시 시작할 때, 이전 `boot_id`에서 `RUNNING`으로 남아 있던 작업은 자동으로 **`INTERRUPTED`** 상태로 전환하고, 사용자가 UI에서 **체크포인트부터 재개(`POST /api/office/jobs/{id}/resume`)** 할 수 있게 한다.

### 기존 Core 모듈 재사용 및 격리 매핑
| 대상 | 기존 위치 | Office 모듈에서의 역할 및 확장 | 격리 규칙 |
| :--- | :--- | :--- | :--- |
| **검색 엔진** | `studio_core/web_search.py`, `search.py` | Hybrid RRF 검색, 카탈로그 필터, `related_text()` 인용 추출 | `index/vectors.npy`·`index/studio/*` 직접 쓰기 금지; 프로젝트별 **`allowed_sources`** 화이트리스트 필터 적용 |
| **LLM · 키** | `studio_core/providers.py`, `credentials.py` | `structured_answer(schema)` (**신설**: Ollama `format`, Gemini `response_json_schema`), `get_gemini_api_key()` | 외부 모델 전송 시 별도 승인 게이트 통과 및 `Q09` PII 마스킹 |
| **기획서 연동** | `studio_core/planning.py` (`planning/projects/*.json`) | 기존 GDD(`title`, `idea`, `confirmed`, `sections`)를 PPT `Brief + Outline` 초안 시드로 임포트 | 원본 GDD JSON 수정 금지; 스냅샷 해시만 `source_refs`로 참조 |
| **HTTP · lock** | `studio_core/http_utils.py`, `common.py`, `index_lock.py` | `read_json_dict`, `run_json`, `attachment_headers`, `terminate_process_tree`, `index_lock` | `office_core/office_http.py`를 `/api/office/*`로 `web_api.create_app()`에 마운트 |
| **프론트엔드** | `frontend/src/api.js`, `main.jsx` | `get`/`post` 래퍼, `LazyToolView` 기반 **`발표자료` 지연 로딩 탭** 추가 | 기존 `자료 질문`·`기획서`·`전자책` 상태와 독립 유지 |

---

## 03. 기능 요구사항(FR) 및 비기능 요구사항(NFR)

### 기능 요구사항 (번호순 정렬)
| ID | 우선 | 요구사항 | 수락 조건 |
| :--- | :---: | :--- | :--- |
| **FR-01** | P0 | 프로젝트 생성·자료 등록 | 목적·대상·디자인 기준·분량(`duration_min`/`slide_count_target`) 저장 및 누락 시 안내 |
| **FR-02** | P0 | PPTX 요소 추출 | 마스터·테마(`schemeClr`)·레이아웃·도형·텍스트·표·차트·이미지 관계(`rId`)와 좌표(EMU)·z-order 기록 |
| **FR-03** | P0 | 디자인 프로필 | 자동 후보 추출 후 사용자가 승인·수정·요소 잠금(`locked`) 및 `min_font_pt` 지정 가능 |
| **FR-04** | P0 | 슬라이드 라이브러리 | 슬라이드 유형·출처·유효성·재사용 등급으로 검색 |
| **FR-05** | P0 | 내용/근거 검색 | 프로젝트 `allowed_sources` 범위 내 주장(`Claim`)마다 원본 문서·위치·버전 해시 식별 |
| **FR-06** | P0 | 발표 기획 | 평가 기준(`Requirement`)을 목차에 매핑, 사용자 승인 후 3단계 분할 제작 진행 |
| **FR-07** | P0 | PPTX 컴파일 | 텍스트·표·지원 차트가 편집 가능하고 기준 덱 원본 보존 및 차트 워크북 독립화 |
| **FR-08** | P0 | 품질 검수 | COM 실측 넘침·폰트 대체·누락·수치 불일치·파일 손상·정보 유출 탐지 및 `BLOCK` 시 차단 |
| **FR-09** | P0 | 검토·승인·출력 | 미리보기·출처·오류 확인 후, 승인 리비전 해시 일치 시에만 출력(폰트 포함 저장 옵션 지원) |
| **FR-10** | P0/P1 | 표 데이터·기획서 연동 | **P0:** 기존 `Planning` GDD → `Brief + Outline` 시드 변환 / **P1:** `XLSX`/`CSV` 파싱 및 코드 수치 검증 |
| **FR-11** | P1 | 시각 AI 검수 | 렌더 이미지 기반 위치·시각 결함 `bbox`와 수정 제안 JSON 반환 |
| **FR-12** | P1 | 부분 재생성 | 선택한 `slide_id`만 변경하며 `locked_shape_ids`·`locked_element_ids` 및 비선택 슬라이드 보존 |
| **FR-13** | P1 | 피드백 학습 | 사용자가 최종 승인한 수정 diff만 프로필 및 슬라이드 후보 순위에 반영 |
| **FR-14** | P1 | 외부 연동 | 승인된 `/api/office/*` 및 MCP(`localstudyai_mcp.py`)로 조회·초안 생성 허용(자동 승인·제출 금지) |

### 비기능 요구사항
| ID | 항목 | 세부 기준 |
| :--- | :--- | :--- |
| **NFR-01** | 원본 무결성 | 등록 전후 원본 PPTX·문서·`XLSX`의 SHA-256 일치 및 Core 인덱스 파일 불변 유지 |
| **NFR-02** | 추적성 (Audit) | `job_id`, 입력 해시, 모델·프롬프트·프로필 버전, `evidence_ids`, QA 이력을 불변 리비전에 기록 |
| **NFR-03** | 복구성 | `OfficeJobRunner` 체크포인트 및 서버 재시작 후 **`INTERRUPTED → resume`**·안전 취소·재시도 제공 |
| **NFR-04** | 접근 제어 | 프로젝트별 **`allowed_sources`** 화이트리스트 및 `/api/office/*` 인증 미들웨어로 범위 외 자료 검색·노출 차단 |
| **NFR-05** | 재현성 | 동일 `DeckIR`과 고정 렌더 환경(동일 PowerPoint·설치 폰트)에서 동일 내용·레이아웃 재생성(ZIP 바이트 동일성 제외) |
| **NFR-06** | 단일 COM 안전 격리 | 단일 인스턴스 PowerPoint에서 **워커가 연 문서만 `Close()`**, 기존 사용자 창 유지, `pre_pids` 델타로 워커 기동 PID만 타임아웃 정리 |
| **NFR-07** | 성능 목표 *(초기 목표치)* | 20장 기준 덱 분석 **≤ 2분**, 슬라이드당 COM 렌더+실측 **≤ 3초**, 20장 생성~1차 QA(로컬 8K 모델) **≤ 10분** *(P0-0 PoC 실측 후 보정)* |

---

## 04. 원본 PPTX, 스트리밍 쿼터 및 구조화 데이터(`XLSX`/`CSV`) 분석

### 업로드 스트리밍 · ZIP 방어 한도
미디어가 포함된 PPTX는 수백 MB에 달할 수 있으므로 기존 `await item.read()` 전체 메모리 로드를 금지한다.
- **스트리밍 저장:** HTTP 멀티파트 업로드 수신 시 **1 MB 청크 단위**로 임시 파일에 기록하면서 동시에 SHA-256 해시를 계산한다.
- **수치 제한 (고정 쿼터):** 단일 업로드 최대 **`200 MB`**, ZIP 내부 최대 엔트리 **`2,000`개**, 압축 해제 총량 상한 **`600 MB`**, 압축률(해제/압축) 상한 **`30:1`**. 초과 시 즉시 중단 및 임시 파일 삭제.

### PPTX 처리 파이프라인
1. **입구 검증:** 확장자(`.pptx`), MIME, ZIP 방어 한도, 경로 탐색 차단 → SHA-256 생성 → `office_data/blobs/` 읽기 전용 등록.
2. **PresentationML 관계 추적:** `ppt/presentation.xml` + `.rels` 관계를 따라 슬라이드 순서, 마스터, 레이아웃, 테마(`theme1.xml`), 미디어, 차트(`ppt/charts/*.xml`), 임베디드 워크북(`ppt/embeddings/*.xlsx`), 노트를 추출한다.
3. **OOXML 상속·변환 해석:** `p:grpSp` 그룹 누적 변환 및 z-order를 반영하고 `직접 run/shape → Layout Placeholder → Master(txStyles) → Theme(clrScheme/fontScheme)` 순으로 상속을 해석한다. 해석 불가 값은 `unknown`으로 둔다.
4. **원본 렌더링 및 환경 기록:** §11 단일 인스턴스 안전 프로토콜을 따르는 COM 워커로 썸네일·전체 PDF/PNG 및 `TextFrame2` 좌표를 추출한다. 실패 시 XML 결과만 보존하며 `reuse_grade='PARSE_ONLY'`로 제한한다.
5. **멀티모달 벡터화 (V1 워커 분리):** 텍스트 의미 벡터는 즉시 생성하고, 슬라이드 이미지 벡터는 `index_lock(STUDIO_DIR)`으로 직렬화된 별도 `office_vision_worker.py`에서 `EmbeddingGemma 2` 전체 모델(비전 포함)을 일시 로드해 생성한다.

| 추출 그룹 | 주요 필드 |
| :--- | :--- |
| **Deck** | `slide_size`(EMU), `master`/`layout`/`theme` ID, 언어, 원본 SHA-256 |
| **Shape** | `stable_shape_id`, `x`/`y`/`w`/`h`(EMU), 정규화 좌표(`0~1`), 회전, `group_id`, `z_order` |
| **Text** | 문단/`run`, 글꼴·크기·색·정렬·행간, `placeholder` 유형, **`autofit` 설정(`normAutofit`/`none`)**, 실제/상속 스타일 |
| **Visual** | `fill`, `line`, `opacity`, 이미지 crop, 원본 미디어 참조(`rId`), 차트·표 구조 |
| **Semantic** | 제목, 본문, 노트, 역할(표지/문제/차트/비교/로드맵/예산 등), 정보 밀도 |
| **Quality** | 렌더 성공 여부, 재사용 등급(`HIGH`/`MEDIUM`/`LOW`/`LOCKED`/`PARSE_ONLY`), 금지 요소, 권리/승인 상태 |

### 구조화 데이터(`XLSX`/`CSV`) & 예외 처리
- `XLSX`/`CSV` 예산·실적·일정은 `openpyxl`/`csv`로 시트명, 범위, 열 헤더, 단위(`원`/`천원`/`백만원`/`%`), 기간, 합계 행을 파싱해 **`datasets` 테이블**에 불변 스냅샷으로 저장한다.
- `.ppt`(변환 요청), 암호화 파일(해제 요청), `.pptm` 매크로·외부 링크(실행 및 자동 조회 전면 금지), SmartArt/OLE(고정 요소·대체안), 깨진 ZIP/rels(즉시 격리).

---

## 05. 디자인 프로필, 잠금 및 슬라이드 후보 검색 정책

### 프로필 스키마와 잠금
`DesignProfile`에는 `palette`(역할→RGB), `typography`(역할→font/size/weight + **`min_font_pt` 하한** + **`autofit_policy`**), `grid/margins`, `logo_asset`, `footer`, `chart_style`, `shape_rules`, `density_range`, `forbidden_patterns`, `approved_masters`, `layout_families`, 문서 유형별 예외 규칙을 저장하며 모든 값에 `source_ref`, `confidence`, `locked`를 둔다.
- **적용 우선순위:** `명시적 브랜드 지침` > `사용자 승인 프로필` > `기준 PPT에서 추론한 값` > `기본값`.

| 모드 | 허용 편집 | 금지/주의 |
| :--- | :--- | :--- |
| **PRESERVE** | 기존 슬롯에 내용만 대체 | 로고·마스터·좌표 변경 금지, 넘치면 분량 조정(잠금 Autofit은 `min_font_pt` 준수 검증) |
| **REFINE (권장)** | 같은 브랜드 내 여백·계층·배치 개선 | 잠금 토큰 위반 금지, 생성 텍스트 슬롯 Autofit 해제, 새 레이아웃은 검수 |
| **REDESIGN** | 승인 토큰 내 신규 구성 | 브랜드 변경·외부 이미지 무단 사용 금지 |

### 슬라이드 후보 검색 알고리즘 & AI Slop 예방
프로젝트 권한, 승인 상태, 종횡비(16:9/4:3), 브랜드, 편집 가능 여부, 필요 슬롯 유형으로 **hard filter** 후 아래 정규화 점수로 정렬한다.

`score = 0.30 × role + 0.25 × capacity + 0.20 × structure + 0.15 × visual + 0.10 × approval`

- 이미지 벡터(`visual`, V1 워커 생성분)가 아직 없는 경우 해당 항을 제외하고 나머지 4개 가중치를 합 1.0으로 재정규화한다. 상위 8개(설정값) 후보를 조회하고 직전 2장 이내 동일 레이아웃 연속 사용 시 감점 패널티를 적용한다.
- 장식용 반복 카드, 무근거 아이콘, 추상 문구, 팔레트 남용은 `Q08`(`WARN`)으로 감점하며, 저품질 참고 슬라이드는 사용자 승인 단계에서 재사용 풀에서 제외한다.

---

## 06. Content RAG(`allowed_sources`), `structured_answer` 및 3단계 분할 생성

### `allowed_sources` 기반 근거 검색 및 검증
- 현재 LocalStudyAI Core 인덱스는 단일 사용자 전역 DB이므로, 프로젝트 생성 시 선택된 문서·폴더 목록을 프로젝트 **`allowed_sources` 화이트리스트**로 고정한다.
- 검색 시 Core `web_search._hybrid_hits`를 넉넉한 후보 풀(예: `max(k*4, 40)`)로 호출한 뒤 `allowed_sources` 밖 문서를 코드에서 즉시 걸러내거나, `web_search.retrieve()`에 다중 `sources` 필터 인자를 확장해 범위 외 인용을 차단한다.
- 숫자·날짜·단위·고유명사는 **`datasets` 테이블(`XLSX`/`CSV`) 또는 원문 직접 발췌**를 최우선 근거로 사용한다.
- 주장(`Claim`)은 `fact`/`target`/`assumption`을 분리하고, 공고 평가 항목은 `requirement_id`로 슬라이드 커버리지를 추적하며, 근거 없는 **`UNVERIFIED`** 주장은 최종 승인을 차단한다.

### 기획 데이터 구조
| 항목 | 핵심 필드 및 제약 |
| :--- | :--- |
| **Brief** | `purpose`, `audience`, `duration_min`, `slide_count_target`, `language`, `profile_id`, `seed_planning_id?` |
| **Requirement** | `id`, `text`, `required`, `source_ref`, `covered_slide_ids` |
| **Dataset** | `id`, `source_ref_id`, `sheet`, `range`, `unit`, `rounding_policy`, `columns_json`, `rows_json`, `totals_json` |
| **Claim** | `id`, `text`, `kind`(`fact`/`target`/`assumption`), `value`, `unit`, `period`, `evidence_ids`, `status` |
| **OutlineItem** | `slide_id`, `section`, `role`, `takeaway`, `claim_ids`, `visual_type`, `seconds`, `requirement_ids` |
| **SpeakerNotes** | 핵심 설명, 전환 멘트, 인용 근거 ID, 예상 발표 시간 |

### `structured_answer` 기반 3단계 분할 생성 (`8K` 로컬 LLM 대응)
기존 `providers.stream_answer()`는 스트리밍 텍스트 전용으로 JSON 구문 오류 위험이 있으므로, `providers.py`에 **`structured_answer(provider, model, system, prompt, schema)`** 를 추가한다 (Ollama: `format=schema` + `think=False` + `num_ctx=8192`, Gemini: `response_mime_type="application/json"` + `response_json_schema=schema`).

1. **Stage 1 (`Brief` & `Requirements` · JSON Schema):** 입력 문서·공고·`Planning` GDD에서 필수 요구사항과 핵심 사실/수치 목록만 추출.
2. **Stage 2 (`Outline` · 사용자 승인 게이트):** 슬라이드 장수, 역할, 1문장 `takeaway`, 연결된 `claim_ids`·`dataset_ids`만 구조화해 사용자 목차 승인 수신.
3. **Stage 3 (`SlideIR` · 슬라이드 단위 분할 생성):** 승인된 목차 각 항목에 대해 해당 슬라이드의 근거(`evidence_ids`), `Dataset`, 레이아웃 후보 2~3개만 주입해 1장 단위로 `structured_answer` 호출 + `jsonschema` 재검증(실패 시 최대 2회 재시도).

### 예시: 정부지원사업 · 기술 발표 매핑
| 슬라이드 역할 | 핵심 내용 / 연결 자료 |
| :--- | :--- |
| 표지 · 사업 개요 | 사업명 · 신청자 · 발표 목적 / 지원서 표지 또는 `Planning` GDD 개요 |
| 문제 · 필요성 | 해결 대상과 현장 수요 / 시장 근거 · 제안서 |
| 해결책 · 차별성 | 제품 · 기술 아키텍처 / 기술 명세서 · 소스코드 · 시스템 도식 |
| 사업화 · 일정 | 실행 계획 및 마일스톤 / 사업계획서 · 일정표(`Dataset`) |
| 예산 · 성과 | 비용 합계 · 목표 · 기대 효과 / 예산 `XLSX` (`Dataset`) · 검증 실적 |

---

## 07. 데이터 모델, SQLite WAL 스키마 및 저장소 수명주기

### 논리 스키마 (14개 테이블 · 기존 Core DB와 완전 분리)
MVP는 단일 워크스페이스(`workspace_id='default'`)를 사용하며, 프로젝트 간 격리는 `project_id`와 `source_refs`(`allowed_sources`)로 강제한다.

| 테이블 | 핵심 필드 및 관계 |
| :--- | :--- |
| `projects` | `id`, `workspace_id` (`'default'`), `brief_json`, `active_revision_id`, `status`, `created_at` |
| `source_refs` | `id`, `project_id`, `core_doc_id`, `rel_path`, `version_hash`, `locator_json`, `excerpt_hash` *(프로젝트 allowlist 겸용)* |
| `datasets` | `id`, `project_id`, `source_ref_id`, `name`, `sheet`, `unit`, `rounding_policy`, `data_json`, `totals_json`, `hash` |
| `decks` | `id`, `project_id`, `file_hash`, `blob_uri`, `slide_size`, `parse_status`, `font_list_json` |
| `slides` | `id`, `deck_id`, `ordinal`, `native_id`, `role`, `text`, `scene_json`, `thumbnail_uri`, `reuse_grade` |
| `slide_vectors` | `slide_id`, `kind`(`text`/`image`), `model_id`, `model_version`, `dim`, `vector_ref` |
| `profiles` | `id`, `workspace_id`, `version`, `rules_json`, `approval_state`, `provenance` |
| `templates` | `id`, `source_slide_id`, `profile_id`, `slots_json`, `locked_shapes_json`, `reuse_grade` |
| `revisions` | `id`, `project_id`, `parent_id`, `profile_version`, `outline_json`, `ir_uri`, `state`, `content_hash` |
| `evidence` | `id`, `revision_id`, `slide_id`, `claim_id`, `source_ref_id`, `dataset_id`, `verified_state` |
| `jobs` | `id`, `project_id`, `revision_id`, `state`, `stage`, `boot_id`, `pid`, `checkpoint_json`, `progress_json`, `attempt`, `idempotency_key` |
| `artifacts` | `id`, `revision_id`, `type`(`pptx`/`pdf`/`thumb`/`qa_report`), `uri`, `hash`, `render_env`, `created_at` |
| `qa_issues` | `id`, `revision_id`, `slide_id`, `rule_id`, `severity`, `shape_ids_json`, `bbox_json`, `status` |
| `feedback` | `id`, `revision_id`, `diff_json`, `scope`, `approval_state`, `created_at` |

### 저장 · 동시성 · 정리 정책
- `office_data/office.sqlite3` 단일 DB에 `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`, `PRAGMA foreign_keys=ON;`, `schema_migrations` 적용.
- 대용량 바이너리(업로드 PPTX/`XLSX`, 렌더 PNG/PDF, IR JSON)는 `office_data/blobs/<sha256[:2]>/<sha256>`에 Content-Addressed 저장해 중복 제거.
- 프로필·리비전은 불변 버전으로 기록하며 원본 변경 시 기존 승인 스냅샷을 유지하고 신규 작업에 `STALE` 전파. 프로젝트 삭제 시 DB·벡터·미참조 `blobs/`·캐시를 함께 정리한다.

---

## 08. `DeckIR` / `SlideIR v1`, Autofit 통제, 심층 클린업 및 폰트 임베딩

### 중간 표현: `DeckIR v1` 전체 계약 (구조 예시)
```json
{
  "schema_version": "1.0",
  "project_id": "prj_01",
  "base_deck_id": "deck_01",
  "profile_version": "prof_v3",
  "min_font_pt": 11,
  "datasets": {
    "ds01": {"source_ref_id": "sr_budget", "unit": "백만원", "rounding": "half_up"}
  },
  "slides": [
    {
      "slide_id": "s03",
      "source_slide_id": "orig_slide_05",
      "template_id": "tpl_comparison_01",
      "mode": "REFINE",
      "takeaway": "문서 검색 시간을 단축하는 구조",
      "locked_shape_ids": ["logo1", "footer_page"],
      "locked_element_ids": ["e1"],
      "elements": [
        {"id": "e1", "kind": "text", "slot_id": "title", "style_token": "title", "text": "문서 검색 자동화", "claim_ids": ["c01"]},
        {"id": "e2", "kind": "chart", "slot_id": "main", "style_token": "chart.primary", "dataset_id": "ds01", "chart_type": "bar", "claim_ids": ["c01"]},
        {"id": "e3", "kind": "table", "slot_id": "side_summary", "style_token": "table.default", "dataset_id": "ds01", "claim_ids": ["c02"]}
      ],
      "evidence_ids": ["ev01", "ev02"],
      "notes": "기존 수동 검색과 하이브리드 자동화 구조를 비교 설명한다."
    }
  ]
}
```
IR 요소 종류는 `text`, `image`, `shape`, `line`, `table`, `chart`, `group` 7종이며, 공통 필드는 `id`, `slot_id` 또는 `bbox`, `style_token`, `z`, `claim_ids`, `alt_text`(시각 요소)이다.

### OOXML-Safe 컴파일 · Autofit 통제 · 심층 클린업 · 폰트 임베딩
1. **기준 덱 사본 복제 및 슬라이드 독립화:** 승인 기준 PPTX를 작업 사본으로 복사 후 미사용 슬라이드를 뒤 인덱스부터 `sldIdLst` + `.rels` 정리 삭제한다. 슬라이드 복제 시 `rId`, 미디어, 노트를 독립 연결하고, **차트 내 임베디드 `.xlsx` 워크북은 슬라이드별 단일 시트 새 워크북으로 재생성**해 교체하지 않은 기존 시트·숨김 범위 잔존과 다른 차트 덮어쓰기를 원천 차단한다.
2. **Autofit 통제 정책 (`B3`):** 생성·수정되는 텍스트 슬롯은 `bodyPr`의 `a:normAutofit`/`a:spAutoFit`을 해제(`ppAutoSizeNone`)하고 프로필 글꼴 크기를 명시해 `min_font_pt` 몰래 축소를 방지한다. `PRESERVE` 모드 등에서 원본 자동 맞춤을 유지한 경우 COM 실측 단계에서 실제 적용된 축소 크기가 `min_font_pt` 이상인지 검증한다.
3. **심층 유출 클린업 (`B4`):** 컴파일 완료 직전 아래 6대 누수 경로를 반드시 정리·재생성한다.
   - `docProps/thumbnail.jpeg` 삭제 또는 새 표지 1페이지 썸네일로 교체(원본 첫 슬라이드 이미지 잔존 차단)
   - `docProps/core.xml`·`docProps/app.xml`·`docProps/custom.xml` 내 이전 작성자·회사명(`Company`, `Manager`)·기존 슬라이드 제목 목록(`TitlesOfParts`)·`customXml/*` 초기화
   - `ppt/comments/*` 및 `ppt/commentAuthors.xml`·`authors.xml` 제거
   - 미참조 `ppt/media/*` 파일 가비지 컬렉션
4. **넘침 해결 및 내보내기 폰트 포함 (`B10`):** 넘침 시 `요약 → 레이아웃 교체 → 2장 분할` 순으로 해결한다. 최종 내보내기(`export`) 시 `embed_fonts=1` 옵션을 선택하면 PowerPoint COM `SaveAs`의 `EmbedTrueTypeFonts`를 적용하며, 사전 `fonttools` `OS/2.fsType` 검사로 임베딩 제한 폰트가 포함된 경우 UI에 대체·라이선스 경고를 표시한다.
5. **원자적 저장 및 재열기 검증:** `.tmp` 저장 후 `python-pptx.Presentation()` 재열기 및 XML 무결성 확인 뒤 `os.replace`.

---

## 09. 작업 상태 머신(`INTERRUPTED` 포함), `/api/office/*` 계약 및 React UI

### 작업 상태 머신
`DRAFT → INGESTING → PROFILE_REVIEW → OUTLINE_REVIEW → GENERATING → RENDERING → QA → REVIEW_REQUIRED → APPROVED → EXPORTED`

오류 `FAILED`, 취소 `CANCELLED`, 재검증 필요 `STALE`, **서버 재시작·비정상 종료 중단 `INTERRUPTED`** (`POST /api/office/jobs/{id}/resume`으로 마지막 체크포인트 재개). 동일 `idempotency_key` 중복 요청은 기존 작업을 반환하며 일시 오류는 최대 2회 재시도한다.

### `/api/office/*` HTTP 계약 (`guard_middleware` 통합)
| 엔드포인트 | 입력 → 출력 | 설명 |
| :--- | :--- | :--- |
| `GET /api/office/projects` | — → `projects[]` | 프로젝트 목록·상태 조회 |
| `POST /api/office/projects` | `brief, allowed_sources[], planning_id?` → `project` | 프로젝트 생성, 허용 원본 등록, `Planning` GDD 시드 |
| `DELETE /api/office/projects/{id}` | — → `{deleted}` | 프로젝트·파생물·캐시 정리 |
| `POST /api/office/projects/{id}/ingest` | 스트리밍 PPTX (`≤ 200MB`) → `job_id` | PPTX 분석·COM 렌더 작업 큐 등록 |
| `POST /api/office/projects/{id}/datasets` | `XLSX`/`CSV` → `datasets[]` | 구조화 표·예산 데이터 등록 |
| `GET /api/office/projects/{id}/profile` | — → `candidates, provenance` | 디자인 프로필 후보 조회 |
| `POST /api/office/projects/{id}/profile/approve` | `rules, locked_keys` → `profile_version` | 프로필 수정·잠금·승인 |
| `POST /api/office/projects/{id}/outline` | `brief, profile_version` → `job_id` | 근거·평가항목 매핑 목차 생성 |
| `POST /api/office/revisions/{id}/outline/approve` | `outline_hash, edits?` → `approval` | 목차 확정 승인 |
| `POST /api/office/revisions/{id}/generate` | `mode, slide_ids?, idempotency_key` → `job_id` | 전체/선택 슬라이드 분할 생성·COM 실측·QA |
| `GET /api/office/revisions/{id}` | — → `revision, slides, qa_issues, evidence` | 리비전 통합 상세 조회 |
| `GET /api/office/revisions/{id}/slides/{slide_id}/preview` | `variant=after\|before` → `image/png` | 전후 비교 슬라이드 PNG |
| `POST /api/office/revisions/{id}/approve` | `review_hash` → `approval_state` | 최종 사용자 승인(`APPROVED`) |
| `GET /api/office/revisions/{id}/export` | `format=pptx\|pdf\|evidence_json\|notes&embed_fonts=0\|1` | 승인 리비전 최종 산출물 다운로드 |
| `GET /api/office/jobs/{id}` | — → `state, stage, progress, issues, recoverable` | 진행 상태·로그 꼬리 조회 |
| `POST /api/office/jobs/{id}/cancel` | — → `{cancelled, state}` | 작업 및 워커 기동 COM PID 안전 중지 |
| `POST /api/office/jobs/{id}/resume` | — → `{resumed, job_id}` | `INTERRUPTED`·실패 작업 체크포인트 재개 *(신규)* |

오류 응답은 `{code, message, job_id?, stage?, retryable, issue_ids?}`이며 주요 코드는 `SOURCE_FORBIDDEN`, `UNSUPPORTED_DECK`, `UPLOAD_TOO_LARGE`, `MISSING_EVIDENCE`, `DATASET_MISMATCH`, `PROFILE_CONFLICT`, `RENDER_FAILED`, `COM_TIMEOUT`, `COM_BUSY_USER_SESSION`, `QA_BLOCKED`, `STALE_REVISION`이다.

### React 3-Pane 검토 UI (`OfficePpt.jsx`)
- `main.jsx` 상단에 **`발표자료`** 탭을 `React.lazy` + `LazyToolView`로 통합(`Gallery Stone & Archival Cobalt`, `Pretendard` + `JetBrains Mono`, 3단계 본문 스케일 `18/15/13px`).
- 좌측(썸네일·QA·잠금 아이콘) / 중앙(**After·Before 비교** 미리보기 + 진행률·중단 재개 배너) / 우측(근거·`Dataset` 원천·잠금 토큰·`선택 슬라이드 재생성`·`승인`·`폰트 포함 내보내기`).

---

## 10. 3단계 결정적 렌더 검증(`TextFrame2` + `PyMuPDF`), `Q01`~`Q10` 및 수정 루프

### 3단계 한글 넘침 · 겹침 · 폰트 결정적 검증 (`B2`, `B3`)
PowerPoint는 넘친 텍스트를 잘라내지 않고 도형 밖으로 그대로 그리며 PDF 텍스트 블록에는 도형 ID가 없으므로, 아래 3단계로 정확히 판정한다.
1. **컴파일 전 사전 추정:** `fonttools`/Pillow 메트릭 × CJK 여유계수(`0.90`)로 예상 줄 수 산출.
2. **1차 실측 — COM 도형별 직접 측정 (도형 ID 1:1 매핑):** 렌더 워커 안에서 각 슬라이드 도형을 순회하며 `Shape.TextFrame2.TextRange.BoundWidth` / `BoundHeight`와 도형 내부 여백(`Width - MarginLeft - MarginRight`, `Height - MarginTop - MarginBottom`)을 직접 비교해 **어느 `shape_id`가 넘쳤는지** 오차 없이 탐지(`Q05`)하고, Autofit 적용 시 실제 축소 폰트 크기가 `min_font_pt` 이상인지 확인한다.
3. **2차 실측 — COM PDF → `PyMuPDF(fitz)` 검증:** 출력된 PDF에서 `page.get_fonts()`로 폰트 대체 여부를 확인(`Q07`)하고, `page.get_text("dict")` 실제 렌더 바운딩 박스와 타 도형 영역 간 **교차 겹침(`Q06`)** 을 수치 검증한다.

### 정적 및 접근성 검사 규칙 (`Q01`~`Q10`)
| Rule ID | 판정 기준 | 조치 |
| :--- | :--- | :--- |
| **Q01** | ZIP/OOXML 관계 손상, `python-pptx` 재오픈 실패 | `BLOCK` |
| **Q02** | 필수 평가 항목(`Requirement`) 누락, 핵심 `Claim`의 `UNVERIFIED` 잔존 | `BLOCK` |
| **Q03** | 수치 합계·단위·기간 불일치, `Dataset` 원천과 차트/표 값 불일치 | `BLOCK` |
| **Q04** | `locked_shape_ids`·잠금 로고·폰트(`min_font_pt`)·팔레트 토큰 위반 | `BLOCK` |
| **Q05** | **COM `TextFrame2.BoundHeight/Width`** 기준 도형 경계 이탈·텍스트 넘침 | `BLOCK` |
| **Q06** | **PyMuPDF `bbox`** 기준 의도하지 않은 도형 간 겹침·정렬·여백 위반 | `WARN` / `BLOCK` |
| **Q07** | `page.get_fonts()` 기준 폰트 누락·대체 렌더 | `WARN` (잠금 폰트 시 `BLOCK`) |
| **Q08** | 3장 이상 연속 동일 레이아웃, 장식 과잉, 근거 없는 추상 문구 | `WARN` |
| **Q09** | 예전 고객명·날짜·워터마크·숨김 슬라이드·노트·**`thumbnail.jpeg`·`app.xml`·`comments`·차트 미교체 시트·미참조 미디어·`customXml`** 잔존 | `BLOCK` |
| **Q10** | **접근성(신규):** 텍스트·배경 명도 대비 부족(본문 `< 4.5:1`, 큰 제목 `< 3.0:1`), 시각 요소 `alt_text` 누락, 읽기 순서(z-order vs 슬롯 순서) 불일치 | `WARN` |

### 시각 AI Critic 및 자동 수정 루프
- 비전 모델(`Qwen3-VL`, `Gemma 4`, `Gemini`)이 슬라이드 PNG·썸네일 보드를 보고 `{rule_id, slide_id, bbox, severity, observation, suggested_patch, confidence}` JSON을 반환한다. 초기 가중치 100점(브랜드 20, 가독성 20, 레이아웃 20, 전달력 20, 덱 구성 10, 절제 10) 기준 **85점+ 및 `BLOCK` 0건**을 목표로 하며 `BLOCK` 존재 시 점수 무관 승인 차단.
- 원인 선택 → 영향 페이지 `SlideIR` patch → 잠금·스키마 검증 → 재컴파일 → 3단계 `RenderVerify` 재평가. 페이지당 **최대 3회** 제한, 동일 오류 반복·악화 시 중단 후 수동 검토(`REVIEW_REQUIRED`) 이동. 사실·예산·브랜드 예외는 AI가 독자 승인하지 않는다.

---

## 11. Windows PowerPoint 단일 인스턴스 COM 안전 프로토콜, 기술 스택 및 보안

### 확정 기술 스택 (실제 환경 대조)
| 영역 | 현황 | 채택 기술 및 판단 근거 |
| :--- | :--- | :--- |
| **백엔드 API · 작업기** | **설치됨** | `Starlette + Uvicorn` (`web_api.py`, `http_utils.py`, 신규 `OfficeJobRunner`, FastAPI 미사용) |
| **프론트엔드 UI** | **설치됨** | `React 19.3.1 + Vite 8.3.8` (`frontend/src/OfficePpt.jsx` 지연 탭 통합) |
| **PPTX 편집** | **설치 필요** | `python-pptx` + `lxml` (슬라이드·워크북·클린업은 OOXML 직접 헬퍼 구현) |
| **표 데이터 파싱** | **설치 필요** | `openpyxl` + 표준 `csv` (`datasets` 파서) |
| **폰트·PDF 검증** | **부분 설치** | `fonttools` (**설치 필요**) + `PyMuPDF(fitz)` · `Pillow` (**설치됨**) |
| **렌더링** | **설치됨** | Windows `POWERPNT.EXE` + `win32com` (**기본**), `LibreOffice` 어댑터 예비 |
| **테스트** | **설치 필요** | `pytest` (및 `.venv` 호환 검증 스크립트) |

### Windows PowerPoint 단일 인스턴스 COM 안전 프로토콜 (`A1`, `A2` 정정)
Microsoft PowerPoint는 단일 인스턴스 COM 서버이므로 `Dispatch` / `DispatchEx` 모두 이미 실행 중인 `POWERPNT.EXE`에 연결되며, COM으로 생성된 프로세스의 부모는 파이썬이 아니라 Windows DCOM(`svchost.exe`)이다. 이를 안전하게 제어하기 위해 아래 5단계 프로토콜을 강제한다.

1. **사전 PID 스냅샷 기록 (`pre_pids`):** `pythoncom.CoInitialize()` 직전 현재 실행 중인 모든 `POWERPNT.EXE` PID 집합을 기록하고 SQLite `jobs`에 저장한다. `index_lock(OFFICE_COM_LOCK)`으로 COM 워커 동시 실행을 직렬화한다.
2. **사용자 활성 세션 정책:** `pre_pids`가 비어 있지 않을 때(사용자가 PowerPoint 작업 중) 설정값 `com_when_user_active`에 따라 ① `allow_headless_doc` (`WithWindow=False`로 조용히 열고 기존 창 비간섭) 또는 ② `defer` (`COM_BUSY_USER_SESSION`으로 대기 안내) 중 선택한다.
3. **비간섭 열기 및 원상 복구:** `DisplayAlerts`의 이전 값을 저장한 뒤 `ppAlertsNone`으로 설정하고, `Presentations.Open(path, ReadOnly=True, Untitled=True, WithWindow=False)`로 열어 PNG + PDF + `TextFrame2.BoundWidth/BoundHeight`를 **1회 열기**로 추출한다. 종료 시 `DisplayAlerts`를 원래 값으로 복원한다.
4. **소유 문서만 닫기 (`Quit()` 제한):** 워커가 연 프레젠테이션 객체만 **`pres.Close()`** 로 닫는다. `app.Quit()`은 **`pre_pids`가 비어 있었고 `app.Presentations.Count == 0`일 때만** 호출한다. 사용자가 열어 둔 창이 있으면 절대 `Quit()`을 호출하지 않는다.
5. **2단계 타임아웃 · 취소 정리:** 작업 타임아웃(예: 슬라이드당 3초 / 전체 120초) 또는 취소 시 ① `common.terminate_process_tree(worker_pid)`로 파이썬 워커를 종료하고, ② 현재 `POWERPNT.EXE` PID 중 **`current_pids - pre_pids`에 속하는 워커 기동 PID만** 종료한다. 사용자 기존 `pre_pids`는 절대 건드리지 않는다.

### 보안 · 운영
- 문서 내 프롬프트·명령·VBA 매크로·외부 링크(`TargetMode="External"`) 차단, `200 MB` 스트리밍 업로드 + ZIP 한도 적용.
- `/api/office/*` 원격 인증(`LOCALSTUDY_AUTH_TOKEN`), 외부 모델 전송 시 사용자 승인 및 `Q09` PII 마스킹, MCP는 조회·초안 생성 전용.
- 소요 시간·토큰량·수정 횟수·COM 실패율·승인율·사람 편집량을 계측하되 원문·키는 로그 제외.

---

## 12. 테스트 계획(`T01`~`T15`), 합성 픽스처 덱 및 기준선 수락 게이트

### 필수 테스트 매트릭스
| ID | 시나리오 | 기대 결과 |
| :--- | :--- | :--- |
| **T01** | 마스터/테마 `schemeClr` 상속, 그룹·회전·복수 레이아웃 | 좌표·색상·스타일·관계 정확히 추출 |
| **T02** | 한글/영문 혼합, 긴 제목, 미설치 폰트 | `fonttools` + COM `TextFrame2` + `PyMuPDF`로 넘침·대체 폰트 탐지 |
| **T03** | 복제 슬라이드 내 다중 차트·표·`XLSX` 예산 합계 | 슬라이드별 독립 단일 시트 워크북으로 편집 가능, 원천 수치 일치 |
| **T04** | 숨김 슬라이드·예전 고객명·노트·**`thumbnail.jpeg`·`app.xml`·`comments`·미참조 미디어·`customXml`** | `Q09` 검수에서 모든 잔존·유출 흔적 `BLOCK` |
| **T05** | `.ppt`, 암호화, `.pptm` 매크로, 외부 링크, **`200MB` 초과·ZIP 30:1 초과** 입력 | 스트리밍 중단·격리, 메모리 폭증 없음, 원본 SHA-256 유지 |
| **T06** | 근거 누락, 서로 다른 문서 간 수치 충돌 | `UNVERIFIED` 표시 및 최종 승인 차단 |
| **T07** | 브랜드·로고 잠금(`locked_shape_ids`) 및 반복 레이아웃 | 잠금 요소 100% 보존, 반복 경고 |
| **T08** | 부분 재생성, 취소, **서버 재시작 `INTERRUPTED → resume`**, 동일 `idempotency_key` | 선택 슬라이드·체크포인트 기반 일관 복구 |
| **T09** | 프로젝트 **`allowed_sources` 화이트리스트** 밖 자료 검색·인용 시도 | 검색 결과 필터링 및 직접 참조 차단(`SOURCE_FORBIDDEN`) |
| **T10** | 저장 후 `python-pptx`·COM 재오픈 및 `embed_fonts` 옵션 | 복구 대화창 없음, 폰트 임베딩 제한 시 경고 |
| **T11** | 사용자 수정 승인·거절 및 이전 리비전 롤백 | 승인 diff만 반영, 불변 스냅샷 복원 가능 |
| **T12** | LocalStudyAI Core 기존 검색·임베딩·기획서 회귀 | 기존 인덱스 무변경 및 회귀 테스트 전부 통과 |
| **T13** | **단일 인스턴스 COM 안전성:** 사용자 PowerPoint 창이 열린 상태에서 워커 실행·강제 타임아웃 | 사용자 미저장 창·기존 PID 유지, 워커 문서만 닫힘 및 워커 기동 PID만 정리 |
| **T14** | `/api/office/*` 원격 인증(`LOCALSTUDY_AUTH_TOKEN`) 및 SPA 비충돌 | 미인증 `401` 차단, 인증 세션·React 라우트 정상 |
| **T15** | **`structured_answer` JSON 스키마 강제 & `Autofit` 해제·`min_font_pt` 하한** *(신규)* | Ollama/Gemini 유효 `DeckIR` 반환, 임의 축소 우회 차단 |

### 합성 픽스처 덱 전략 (`B9`) 및 현실화된 수락 기준 (`C5`)
- **공개 가능 합성 픽스처 vs 로컬 비공개 골든 덱:** 기밀이 포함된 실제 회사 PPTX는 `.gitignore` 대상인 로컬 전용 `office_data/golden_decks/`에만 보관하고, 저장소(`LocalStudyAI_Studio/tests/fixtures/office/`)에는 코드로 자동 생성한 **공개 가능한 합성 테스트 덱**(마스터 상속·그룹·복제 차트·숨김 슬라이드·더미 `thumbnail.jpeg`·`comments`·노트 포함)을 커밋해 CI/회귀 테스트를 상시 실행한다.
- **무결성·성능 목표:** 지원 범위 덱 재열기 100%, 원본 SHA-256 유지 100%, 필수 주장 근거 연결 100%, `BLOCK` 0건, COM 잔존 PID 0개 및 `NFR-07` 목표 시간 충족(PoC 실측으로 기준 보정).
- **기준선 비교 수락 평가:** 5점 루브릭(브랜드 일관성·가독성·근거 정확성·편집 용이성·전달력)으로 골든 덱 5종 이상에 대해 **사람이 기존 수작업(또는 v0 수동 복사 편집)으로 만든 기준 덱과 1:1 블라인드/전후 비교** 시 동등 이상(평균 4.0/5.0+) 및 수작업 대비 제작·수정 소요 시간 단축률을 실측 기록한다.

---

## 13. 구현 로드맵 및 사용자 승인 체크리스트

| 단계 | 구현 단위 및 완료 기준 |
| :--- | :--- |
| **P0-0 환경·선행 PoC** | `requirements-office.txt`(`python-pptx`, `lxml`, `openpyxl`, `fonttools`, `pytest`), **`providers.structured_answer()` 구현**, **합성 픽스처 덱 빌더**, **OOXML 차트 워크북 독립 복제 + 단일 인스턴스 COM 안전/PID 델타 정리 PoC (`T13`/`T15`)** |
| **P0-1 입력·DB·프로필** | `office.sqlite3` WAL(14 테이블)·스트리밍 `200MB` 업로드·`OfficeJobRunner`(`INTERRUPTED` 복구), PPTX 파서, 프로필 잠금 UI (`T01`/`T05`/`T09`/`T14`) |
| **P0-2 기획·근거 검색** | `allowed_sources` 기반 Core 검색 어댑터, `Planning` GDD 시드 연동, `Claim` 검증, 목차 승인 (`T06`) |
| **P0-3 생성·검수 엔진** | 3단계 분할 `DeckIR`, Autofit 해제·`Q09` 6대 클린업 컴파일러, **COM `TextFrame2` + `PyMuPDF` 3단계 검수**, `Q01`~`Q10`, React 3단 UI (`T02`/`T03`/`T04`/`T07`/`T10`) |
| **P0-4 통합·승인 게이트** | `INTERRUPTED → resume`, Core 회귀 검사, 로컬 골든 덱 5종 비교 수락 평가 (`T08`/`T12`) |
| **P1 고도화** | `office_vision_worker.py`(`EmbeddingGemma 2` 이미지 임베딩, `index_lock`), `XLSX`/`CSV` 예산 정밀 검증, 시각 AI Critic 패치 루프, 부분 재생성, 피드백 학습 (`T11`) |
| **P2 확장** | `localstudyai_mcp.py` 조회·초안 도구 연동, 다중 브랜드, `BookForge`/사업계획서 공통 파이프라인 확장 |

### 구현 착수 전 사용자 승인 체크리스트 (`D01`~`D09`)
- [ ] **D01:** `office_core/`·`office_data/`를 Core와 분리하고 `web_search(allowed_sources)`·`providers(+structured_answer)`·`credentials`·`planning`만 어댑터로 연결하는 구조에 동의하는가?
- [ ] **D02:** MVP는 단일 기준 `.pptx` 재사용·단일 워크스페이스(`default`)에 집중하고 `.ppt`·`.pptm`·SmartArt 완전 편집은 제외하는가?
- [ ] **D03:** 기본 모드를 `REFINE`으로 두고 브랜드 잠금·생성 슬롯 Autofit 해제·목차 승인·최종 리비전 승인을 필수 게이트로 강제할 것인가?
- [ ] **D04:** 로컬 Ollama(`8K` 3단계 분할 생성) 우선 및 Gemini API 전송 시 사용자 승인·`Q09` PII 제거 정책에 동의하는가?
- [ ] **D05:** Windows 기본 렌더러로 **단일 인스턴스 COM 안전 프로토콜 + COM `TextFrame2` & PyMuPDF 3단계 검증**을 채택하며, 사용자 활성 PowerPoint 창 존재 시 `allow_headless_doc` 또는 `defer` 중 어느 기본값을 원하십니까?
- [ ] **D06:** 모든 Office HTTP 경로를 **`/api/office/*`** 로 마운트해 `LOCALSTUDY_AUTH_TOKEN` 원격 인증 가드를 승계하는가?
- [ ] **D07:** MVP에 **`Planning` GDD 시드 변환**을 포함하고, **`XLSX`/`CSV` 정밀 검증**은 P0/P1 중 어느 시점에 우선 포함할 것인가?
- [ ] **D08:** 공개용 합성 픽스처 덱 + 로컬 골든 덱 5종 기준선 비교 및 `T01`~`T15` 게이트를 확정하고 `P0-0`부터 착수할 것인가?
- [ ] **D09:** `발표자료` 탭 통합 시 `frontend/package.json`에 남아 있는 미사용 레거시 `@astryxdesign/*` 패키지를 함께 정리할 것인가?

### 기술 참고 (설계 근거)
- Microsoft Learn, *Structure of a PresentationML document* — https://learn.microsoft.com/en-us/office/open-xml/presentation/structure-of-a-presentationml-document
- Microsoft Learn, *TextFrame2.TextRange / BoundHeight* (Office VBA/COM Reference) — https://learn.microsoft.com/en-us/office/vba/api/powerpoint.textrange2
- `python-pptx` API Documentation (*Slides*, *Charts*, *Placeholder*) — https://python-pptx.readthedocs.io/en/latest/api/slides.html
- PyMuPDF (`fitz`) Text Extraction & Font Inspection — https://pymupdf.readthedocs.io/en/latest/page.html
- *PPTAgent: Generating and Evaluating Presentations Beyond Text-to-Slides* (arXiv:2501.03936) — https://arxiv.org/abs/2501.03936
