# LocalStudyAI Studio

로컬 문서·코드·영상·음성 자료(17,500+ 건)를 로컬 임베딩(`EmbeddingGemma 2`)으로 색인하고, **Ollama 로컬 LLM**과 **Gemini API**를 연계하여 근거 기반 질의응답·기획서 PDF 자동 조판·Notion MCP 동기화·시험지 생성(`Exam Studio`)까지 수행하는 **React + Python 통합 업무 자동화 대시보드**입니다.

---

## 주요 화면 미리보기

### 1. 메인 대시보드 (React + Astryx 7종 테마)
왼쪽 작업 메뉴, 중앙 질의응답 및 코드·문서 뷰어, 오른쪽 원문 출처 인스펙터 패널로 구성되어 있으며 상단에서 7종 테마(Y2K, Neutral, Stone, Gothic, Matcha, Chocolate, Butter)와 라이트·다크 모드를 즉시 전환할 수 있습니다.

![LocalStudyAI Studio Main Dashboard (Y2K)](docs/images/studio-dashboard-y2k.png)

| 다크 모드 (Gothic 테마) | 라이트 모드 (Matcha 테마) |
| :---: | :---: |
| ![Gothic Theme](docs/images/studio-dashboard-gothic.png) | ![Matcha Theme](docs/images/studio-dashboard-matcha.png) |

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

1. **로컬 임베딩 전환을 통한 비용 절감 및 대용량 검색 최적화**
   - 초기 프로토타입(`RAG_Design`)의 클라우드 API 임베딩 방식을 로컬 **`google/embeddinggemma-2`** 모델과 `mmap` 벡터 로더로 전환하여 API 호출 비용을 절감하고 **17,500여 건(20만+ 청크)** 규모의 멀티모달 자료(PDF 본문·이미지, 영상 프레임·음성·Whisper 자막, C#/C++/Python/Shader 코드) 검색 속도를 최적화했습니다.
2. **SHA-256 변경 감지 및 체크포인트 기반 증분 인덱싱 자동화**
   - 자료가 추가될 때 전체 인덱스를 재구축하지 않고, 파일의 SHA-256 해시와 수정 시각을 비교해 변경된 파일만 종류별(`pdf`, `video`, `code`, `text`) 백그라운드 프로세스로 증분 처리합니다. 작업 중단 시 페이지·구간 단위 체크포인트(`.npz`)부터 이어서 복구합니다.
3. **멀티 프로바이더 연계 및 자격 증명 보안 관리**
   - 동일한 로컬 벡터 DB 위에서 **Ollama 로컬 모델(`Qwen3-VL`, `Gemma 4`)** 과 **Google Gemini API**를 드롭다운으로 즉시 전환할 수 있습니다.
   - API 키는 설정 파일에 평문으로 저장하지 않고 **Windows 자격 증명 관리자(`keyring`)** 를 통해 안전하게 보관합니다.
4. **외부 워크플로우 자동화 (MCP 서버 + Notion + PDF 조판)**
   - 16개의 MCP 도구를 제공하는 `localstudyai_mcp.py` 서버를 구축하여 외부 에이전트(Codex/Claude 등)에서 로컬 지식베이스 검색, 기획서 버전 저장, Notion 페이지 갱신, PDF 리포트 출력을 자동화했습니다.
5. **단계별 회귀·어댑터 테스트를 통한 안정성 확보**
   - 인덱스 무결성 보존, 읽기 전용 HTTP 어댑터 보안(루프백 Origin 검증, 경로 탐색 차단), 증분 인덱스 병합, MCP 입출력 등을 검증하는 **44개의 자동화 테스트**(회귀 35개 + HTTP 어댑터 9개)를 통과했습니다.

---

## 프로젝트 구조

```text
LocalStudyAI/
├── LocalStudyAI_Studio/        # 메인 통합 웹앱 (React + Starlette/Uvicorn + Streamlit 도구)
│   ├── frontend/               # React + Astryx 7종 테마 프론트엔드 소스
│   ├── web/                    # 프론트엔드 프로덕션 빌드 자산
│   ├── studio_core/            # 검색(mmap), 프로바이더, 기획서 PDF, MCP, 보안(keyring) 코어 모듈
│   ├── studio_web.py           # 메인 웹 서버 및 내부 도구 런처 (http://127.0.0.1:8501)
│   ├── studio_indexer.py       # SHA-256 체크포인트 기반 종류별 증분 인덱서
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

### 3. Exam Studio 실행
```powershell
cd E:\LocalStudyAI\ExamStudio
.\START_EXAM_STUDIO.bat
```
- 브라우저에서 `http://127.0.0.1:8520/` 접속

---

## 상세 문서

- [Astryx React 대시보드 적용 및 검증 보고서](적용_보고서.md)
- [LocalStudyAI Studio 상세 가이드](LocalStudyAI_Studio/README_KO.md)
- [기획서 자동 작성 및 한글 PDF 조판 가이드](LocalStudyAI_Studio/README_v044_기획서.md)
- [LocalStudyAI MCP & Notion 자동화 가이드](LocalStudyAI_Studio/README_MCP.md)
- [BookForge 전자책 자동 조판 모듈 안내](LocalStudyAI_Studio/BOOKFORGE_MCP.md)
- [10,000+ 소스코드 환경 성능 최적화 노트](LocalStudyAI_Studio/README_v042_성능개선.md)
- [Exam Studio 사용 및 검증 가이드](ExamStudio/README.md)
