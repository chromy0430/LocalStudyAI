# LocalStudyAI Studio

로컬 문서·코드·영상·음성 자료(17,500+ 건)를 로컬 임베딩(`EmbeddingGemma 2`)으로 색인하고, **Ollama 로컬 LLM**과 **Gemini API**를 연계하여 근거 기반 하이브리드 검색·멀티턴 질의응답·기획서 PDF 자동 조판·Notion MCP 동기화·시험지 생성(`Exam Studio`)까지 수행하는 **단일 포트(`8501`) React + Python(Starlette/Uvicorn) 통합 워크벤치**입니다.

---

## 주요 화면 미리보기

### 1. 메인 대시보드 (React 단일 포트 통합 워크벤치)
**Gallery Stone & Archival Cobalt** 디자인 시스템(`Pretendard` + `JetBrains Mono`) 기반으로 재구성한 단일 포트(`8501`) React 대시보드입니다. 기존 `8502` Streamlit `<iframe>` 보조 도구를 모두 제거하고 **자료 질문 · 자료실(인라인 다중 업로드) · 임베딩(증분 실행 및 안전 중지) · 기획서(GDD 편집·PDF 조판) · 전자책 · 전문가 자료 · 설정** 화면을 한 곳에서 제공하며, 상단에서 라이트·다크 모드를 즉시 전환할 수 있습니다.

![LocalStudyAI Studio Main Dashboard (Light)](docs/images/studio-dashboard-light.png)

| 라이트 모드 (Gallery Stone) | 다크 모드 (Archival Ink) |
| :---: | :---: |
| ![Light Mode](docs/images/studio-dashboard-light.png) | ![Dark Mode](docs/images/studio-dashboard-dark.png) |

---

### 2. 문서·기획서 자동 작성 및 A4 한글 PDF 리포트 조판
검색된 자료와 확정 사항을 기반으로 목차 제안부터 절별 초안 작성·버전 관리를 수행하며, ReportLab 기반 조판 엔진으로 **표지·자동 목차·페이지 번호·표 줄바꿈이 적용된 A4 한글 PDF 리포트**와 Markdown·JSON을 자동 생성합니다.

![Automated Planning PDF Report](docs/images/planning-pdf-output.png)

---

### 3. MCP 서버 연동 및 BookForge 전자책·리포트 자동 조판
공식 Python MCP SDK 기반의 stdio 서버(`localstudyai_mcp.py`)를 통해 **Notion 페이지 자동 구성(원문 해시 검증 및 보관 포함)** 과 **BookForge + Typst 기반 다장절 PDF 전자책 자동 조판 및 품질 검사(QC Gate)** 를 지원합니다.

![BookForge Automated Ebook Preview](docs/images/bookforge-ebook-preview.png)

---

### 4. Exam Studio (독립 서브 웹앱 — OCR·자막 추출 및 시험지 PDF 자동 생성)
PDF·스캔 이미지(한국어/영어 로컬 PP-OCRv5)·영상·유튜브 자막·노트에서 학습 내용을 추출·임베딩하고, 문항별 원문 근거가 연결된 **A4/B4 흑백 2단 시험지 PDF 및 정답·해설 PDF**를 자동 생성합니다.

| Exam Studio 웹 대시보드 | 자동 생성된 2단 시험지 PDF 예시 |
| :---: | :---: |
| ![Exam Studio Dashboard](docs/images/exam-studio-dashboard.png) | ![Exam Studio Sample Exam PDF](docs/images/exam-studio-output.png) |

---

## 핵심 아키텍처 및 기술적 특징

1. **로컬 임베딩 · 벡터 노름 캐싱 · 하이브리드 RRF 검색 최적화**
   - 로컬 **`google/embeddinggemma-2`** 모델과 `mmap` 벡터 로더에 **벡터 역노름(`_inv_norms`) 1회 캐싱** 및 **`O(1)` 본문 조회(`text_lookup`)**를 적용하여 **17,500여 건(20만+ 청크)** 규모의 멀티모달 자료 검색 지연을 최소화했습니다.
   - 기본 검색 모드로 **의미 + 키워드(파일명 스템 가중치 포함) 하이브리드 RRF 검색**을 사용하며, 영상 자료 출처에서는 **타임스탬프 프레임 미리보기(`/api/video-frame`)** 및 **인라인 영상 재생(`/api/video`)**을 지원합니다.
2. **단일 포트(`8501`) 통합 및 SHA-256 체크포인트 기반 증분 인덱싱**
   - `8502` Streamlit `<iframe>` 의존을 제거하고 **자료실 다중 드래그 앤 드롭 업로드**, **임베딩 현황·유형별 실행 및 체크포인트 보존 안전 중지(`cancel_job`)**, **기획서 편집·PDF 조판**, **설정** 기능을 모두 `8501` React + Starlette REST API(`studio_http.py`)로 통합했습니다(`--legacy-tools` 옵션 유지).
   - 파일의 SHA-256 해시와 수정 시각을 비교해 변경된 파일만 종류별(`pdf`, `video`, `code`, `text`)로 증분 처리하며, 중단 시 체크포인트(`.npz`)부터 복구합니다.
3. **멀티턴 대화 문맥 유지, 프로바이더 관리 및 원격 접속 보안**
   - **Ollama 로컬 모델(`Qwen3-VL`, `Gemma 4`)**과 **Google Gemini API**(TTS/Imagen/Veo/Live/Embedding 등 비채팅 모델 자동 필터링)를 즉시 전환하며, **멀티턴 후속 질문 문맥 유지**와 브라우저 `localStorage` 대화·모델 자동 저장을 지원합니다.
   - Gemini API 키는 **Windows 자격 증명 관리자(`keyring`)**에 안전하게 저장하며, `LOCALSTUDY_AUTH_TOKEN` 설정 시 **HMAC-SHA256 HttpOnly 세션 쿠키 / Bearer 토큰 인증**으로 외부 접속을 보호합니다(`LOCALSTUDY_BIND_HOST` 지정 가능).
4. **경량 포터블 인덱스 번들(`float16` + `gzip`) 지원**
   - `export_portable_index.py`를 통해 기존 인덱스를 **`float16` `vectors.npy` + `records.json.gz`** 읽기 전용 포터블 번들로 내보내고 `LOCALSTUDY_PORTABLE_DIR` 환경 변수로 구동할 수 있습니다.
5. **외부 워크플로우 자동화 (MCP 서버 + Notion + BookForge)**
   - 16개의 MCP 도구를 제공하는 `localstudyai_mcp.py` 서버를 구축하여 외부 에이전트(Codex/Claude 등)에서 로컬 지식베이스 검색, 기획서 버전 저장, Notion 페이지 갱신, BookForge 전자책 및 PDF 리포트 출력을 자동화했습니다.
6. **회귀·어댑터·통합 기능 검증 체계**
   - 인덱스 무결성 보존, HTTP 어댑터 보안(루프백 검증, 경로 탐색 차단), 증분 병합, 업로드/임베딩 중지/기획서 조판/원격 인증/포터블 번들 로드 및 데스크톱·모바일 UI 동작을 자동화 스크립트와 브라우저 점검으로 검증합니다.

---

## 프로젝트 구조

```text
LocalStudyAI/
├── LocalStudyAI_Studio/        # 메인 단일 포트 통합 웹앱 (React + Starlette/Uvicorn, http://127.0.0.1:8501)
│   ├── frontend/               # React (Gallery Stone & Archival Cobalt, 라이트·다크 모드)
│   ├── web/                    # 프론트엔드 프로덕션 빌드 자산
│   ├── studio_core/            # 검색(mmap·Hybrid RRF), 프로바이더, REST API(studio_http), 원격 인증, 기획서 PDF, MCP, keyring
│   ├── studio_web.py           # 단일 포트 웹 서버 (--legacy-tools 보조 옵션 유지)
│   ├── studio_indexer.py       # SHA-256 체크포인트 기반 종류별 증분 인덱서
│   ├── export_portable_index.py # float16 + records.json.gz 포터블 인덱스 번들 생성기
│   ├── localstudyai_mcp.py     # 공식 Python MCP SDK 기반 stdio 서버 (16개 도구)
│   └── tests/                  # 회귀 및 HTTP 어댑터 자동화 테스트
├── ExamStudio/                 # OCR·영상 기반 시험지 PDF 자동 생성 독립 웹앱 (http://127.0.0.1:8520)
│   ├── backend/                # FastAPI/Starlette 백엔드, PP-OCRv5, SQLite, 2단 PDF 조판기
│   ├── frontend/               # React 프론트엔드
│   └── tests/                  # Exam Studio 검증 테스트
├── docs/images/                # 대시보드 및 자동 조판 결과물 스크린샷
├── build_index.py              # 기본 멀티모달 인덱스 빌더
└── app.py                      # 초기 단일 스트림릿 검색 앱
```

---

## 빠른 실행 방법

### 1. LocalStudyAI Studio 실행
```powershell
cd E:\LocalStudyAI
.\LocalStudyAI_Studio\START_STUDIO.bat
# 또는
.\.venv\Scripts\python.exe .\LocalStudyAI_Studio\studio_web.py --open-browser
```
- 브라우저에서 `http://127.0.0.1:8501/` 접속

### 2. 종류별 증분 인덱싱 (CLI)
```powershell
.\.venv\Scripts\python.exe -u .\LocalStudyAI_Studio\studio_indexer.py --type all
# 개별 실행: --type pdf | video | code | text
```

### 3. 경량 포터블 인덱스 내보내기 및 원격 인증 실행 (선택)
```powershell
# float16 + gzip 읽기 전용 포터블 번들 생성
.\.venv\Scripts\python.exe .\LocalStudyAI_Studio\export_portable_index.py --out .\portable_bundle

# 포터블 번들 + 원격 접속 비밀번호 보호 활성화 실행
$env:LOCALSTUDY_PORTABLE_DIR = "E:\LocalStudyAI\portable_bundle"
$env:LOCALSTUDY_AUTH_TOKEN = "your-strong-passphrase"
$env:LOCALSTUDY_BIND_HOST = "0.0.0.0"
.\.venv\Scripts\python.exe .\LocalStudyAI_Studio\studio_web.py
```

### 4. Exam Studio 실행
```powershell
cd E:\LocalStudyAI\ExamStudio
.\START_EXAM_STUDIO.bat
```
- 브라우저에서 `http://127.0.0.1:8520/` 접속

---

## 상세 문서

- [LocalStudyAI Studio 상세 가이드 (v0.5)](LocalStudyAI_Studio/README_KO.md)
- [디자인 시스템 가이드 (DESIGN.md)](LocalStudyAI_Studio/frontend/DESIGN.md)
- [기획서 자동 작성 및 한글 PDF 조판 가이드](LocalStudyAI_Studio/README_v044_기획서.md)
- [LocalStudyAI MCP & Notion 자동화 가이드](LocalStudyAI_Studio/README_MCP.md)
- [BookForge 전자책 자동 조판 모듈 안내](LocalStudyAI_Studio/BOOKFORGE_MCP.md)
- [10,000+ 소스코드 환경 성능 최적화 노트](LocalStudyAI_Studio/README_v042_성능개선.md)
- [초기 React 대시보드 적용 및 검증 보고서 (아카이브)](적용_보고서.md)
- [Exam Studio 사용 및 검증 가이드](ExamStudio/README.md)
