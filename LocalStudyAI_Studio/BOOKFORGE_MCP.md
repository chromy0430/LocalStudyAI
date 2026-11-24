# LocalStudyAI BookForge 사용 안내

BookForge를 LocalStudyAI MCP의 선택적 전자책 모듈로 추가했다. 기존 Streamlit 화면을 거치지 않고 Codex 등 MCP 호스트에서 자료 조사 → 원고 작성 → PDF 조판을 진행한다. 원고의 사실 대조와 지면 검토는 호스트가 수행한다. 원고를 자동으로 모두 집필하는 별도 로컬 모델을 설치한 것은 아니다.

## 새 도구 6개

| 도구 | 기능 |
|---|---|
| bookforge_status | 설치 상태·고정 커밋·사용 절차 확인 |
| find_ebook_sources | 현재 임베딩 메타데이터의 키워드 검색·페이지네이션 |
| create_ebook_project | 인덱스에 있는 파일·PDF 쪽수 확인 후 출처 수집 |
| read_ebook_project | 원문·쪽수·해시·원고 읽기 |
| save_ebook_chapters | 출처 ID 인용이 있는 장과 불변 원고 이력 저장 |
| export_ebook_pdf | BookForge 조판·품질 검사·전체 지면 미리보기 생성 |

`localstudyai://ebook-workflow` 리소스에 호스트용 상세 절차를 제공한다. 기존 도구 10개와 합쳐 도구 16개가 등록된다. 이미 실행 중인 Codex MCP 연결은 도구 목록이 갱신되지 않을 수 있으므로, 새 도구가 보이지 않으면 LocalStudyAI MCP를 다시 연결하거나 Codex를 재시작한다.

## 다음 책을 요청하는 예

“LocalStudyAI에 임베딩된 자료에서 컴퓨트 셰이더 관련 내용을 찾아 BookForge 전자책으로 만들어줘. 먼저 실제 출처와 쪽수를 확인하고, 자료 해설과 새 실습을 구분해 줘. PDF 검사와 지면 확인을 마친 최종본, 원고, 출처 목록을 함께 줘.”

검색은 기존 인덱스의 본문·파일명에 대한 키워드 OR 검색이다. 셰이더/쉐이더는 shader와 HLSL도 함께 찾는다. 의미 검색은 기존 search_materials 도구를 사용할 수 있다. 이 모듈 자체는 임베딩 모델을 새로 불러오거나 자료를 재임베딩하지 않는다.

출처 선택 형식은 `[{"file":"pdfs/example.pdf","pages":[35,36]}]`이다. PDF 쪽수는 1부터 시작하는 실제 파일 쪽수다. PDF 이외의 자료는 pages를 생략하며, 이미 인덱싱된 본문·행 범위·시간 구간을 사용한다. PDF 120쪽, 원문 파일 12개까지 한 프로젝트에서 선택할 수 있다. 추출이 불가능하거나 글자가 손상된 PDF는 중단하여 원문 확인을 요청한다.

원고의 각 장에는 title, summary, body, source_ids가 필요하다. body는 `# 장 제목`으로 시작하고 `[S1, PDF 35쪽]` 같은 인용을 포함한다. 도구는 알려진 출처 ID와 인용 유무를 검사하지만, 각 문장의 사실성까지 자동으로 인증하지는 않는다. 편집자가 원문과 대조해야 한다.

## 설치 경로와 데이터 정책

- 앱: `E:\LocalStudyAI\LocalStudyAI_Studio`
- BookForge: `E:\LocalStudyAI\tools\bookforge`
- Typst: `E:\LocalStudyAI\tools\typst\typst.exe`
- 책: `E:\LocalStudyAI\planning\ebooks\<book_id>`
- 백업: `E:\LocalStudyAI\backups\bookforge-20261112-164555`

BookForge는 MIT 라이선스의 https://github.com/gongnyang/bookforge 에서 커밋 `3f1e85ee501f5984acb8cd6d92ecb7a4c3fb5374`를 고정했다. 원본 scripts/styles/templates와 검사 기준을 수정하지 않았다. 폰트 라이선스도 배포본 안에 보존했다. 조판기는 공식 Typst 0.14.2다. 현재 통합은 practical 스타일, 외부 이미지 없는 로컬 PDF 경로를 지원한다. 원본 PDF/영상/코드/일반 문서, 임베딩·체크포인트·인덱스에는 쓰지 않는다.

BookForge가 설치되지 않아도 기존 MCP 서버와 기획서 기능은 로드된다. bookforge_status가 unavailable을 반환하고 전자책 생성·출력만 중단된다. 전자책 출력은 별도 API 호출이나 Notion 게시를 수행하지 않는다. 출처 수집 뒤 원문 해시가 달라지면 출력 전에 중단한다.

## 직접 실행 명령

Codex에 등록된 기존 MCP 실행 명령은 다음과 같다. 표준 입력으로 MCP 요청을 기다리는 서버이므로 단독 실행하면 대기하는 것이 정상이다.

```powershell
& 'E:\LocalStudyAI\.venv\Scripts\python.exe' 'E:\LocalStudyAI\LocalStudyAI_Studio\localstudyai_mcp.py'
```

이번 책을 BookForge에서 직접 다시 조판·검사하려면 다음을 실행한다. 원고를 편집했을 때는 final이 무효화되고 품질 검사를 통과해야 다시 생성된다.

```powershell
$env:PYTHONUTF8 = '1'
$env:PATH = 'E:\LocalStudyAI\tools\typst;' + $env:PATH
$book = 'E:\LocalStudyAI\planning\ebooks\20bdbd2b4c0b4bb2b8dfaab4d08ac0a8'
& 'E:\LocalStudyAI\.venv\Scripts\python.exe' 'E:\LocalStudyAI\tools\bookforge\scripts\build.py' $book
& 'E:\LocalStudyAI\.venv\Scripts\python.exe' 'E:\LocalStudyAI\tools\bookforge\scripts\qc_gate.py' $book
```

필요한 라이브러리는 requirements-mcp.txt에 선언했다. 현재 환경에서는 markdown-it-py와 PyMuPDF가 이미 설치되어 있어 앱 환경을 변경하지 않았다. 테스트용 pytest만 별도 작업 폴더에 설치했다.

## 이번 결과와 검증 범위

책은 32쪽·7장이다. 기존 인덱스의 원본 PDF 2개, 총 43쪽을 출처로 사용했다. 원고 인용 62곳의 쪽수와 본문 92문단의 PDF 반영을 확인했다. 전체 지면 축소판과 표지·목차·본문 표·컴퓨트 설명의 개별 지면도 확인했다. 셰이더를 Unity에서 컴파일·실행한 검증은 포함하지 않는다.

기존 테스트와 새 출처/전자책 테스트 총 35개가 통과했다. 실제 stdio MCP 연결에서 도구 등록, 출처 검색·수집·조회, 원고 저장, PDF 출력까지 수행했다. 초기 출력에서 자식 조판 프로세스가 MCP 표준 입력을 상속해 시간 초과가 발생했으며, 입력을 DEVNULL로 분리한 뒤 동일 프로젝트의 출력이 정상 완료됐다.

BookForge quality PASS에는 Typst 경로에서 적용되지 않는 HTML 검사 및 앞부속 프레임 선언 부재 관련 경고가 남는다. 이를 숨기거나 검사 기준을 완화하지 않았다. 원본 gate-report.json을 결과물에 포함했다.
