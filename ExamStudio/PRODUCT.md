# Exam Studio
## Platform
독립 웹앱. LocalStudyAI의 코드·원본·인덱스·임베딩·계정 저장소에 의존하지 않는다.
## Confirmed scope
PDF, 직접 작성한 노트, 사진 및 시각 자료, 영상 파일, 유튜브 링크에서 학습 자료를 추출하고 임베딩하여 시험지를 만든다. 근거 위치와 원본을 확인할 수 있어야 한다.
사용자가 Astryx의 7개 테마를 변경한다. PDF는 사용자 제공 이미지처럼 흑백 2단, 중앙선, 과목명, 지문/보기 상자, 번호와 선택지를 갖춘다. 정답·해설은 별도 파일이다.
## Implementation assumptions
첫 버전은 로컬 PC에서 실행한다. React/Astryx + Python API를 사용한다. 설치된 Ollama 모델 서비스는 공유할 수 있지만 사용자 데이터와 임베딩은 ExamStudio/data에만 저장한다. 공개 배포와 로그인은 이번 버전에 포함하지 않는다.
