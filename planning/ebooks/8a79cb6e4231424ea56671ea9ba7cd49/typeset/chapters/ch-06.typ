#import "../_style/theme.typ": *

#bf-chapter("메타데이터와 복귀", summary: [키 삭제와 접속 화면 복구에서 반환 값과 부수 효과를 읽는다.])

== 09. 아이템 메타데이터 키 제거하기

7DaysToDie · ItemValue.cs · 196–202행. \[S9\]

```csharp
public bool RemoveMetaData(string name)
{
  bool flag = false;
  if (this.Metadata != null)
    flag = this.Metadata.Remove(name);
  return flag;
}
```

#strong[기능 설명.]; 아이템에 붙은 메타데이터에서 지정한 이름의 항목을 제거하고 그 결과를 반환한다. flag를 false로 시작한 뒤 Metadata가 있을 때만 Remove(name)을 호출한다. 따라서 메타데이터 컬렉션이 없는 경우에는 false를 반환한다. 컬렉션이 있는 경우에는 Remove가 돌려준 결과가 최종 반환 값이 된다.

#strong[처리에서 읽을 점.]; 이 함수는 메타데이터 전체를 비우거나 아이템을 삭제하지 않는다. name에 해당하는 항목 하나를 대상으로 한다. 컬렉션을 새로 만드는 처리도 없으므로 메타데이터가 없는 아이템을 수정하기 위해 빈 컬렉션을 추가하지 않는다. 이처럼 반환 값과 부수 효과를 분리해 읽으면, false가 반드시 예외나 실행 실패를 뜻하는 것은 아니라는 점을 이해할 수 있다.

#strong[의존성과 확인 과제.]; 같은 클래스의 다른 메서드는 메타데이터를 추가하거나 갱신하지만 이 함수는 삭제 요청을 감싼 작은 경로다. 편집 확인 과제로 컬렉션 없음, 키 없음, 키 있음의 세 상태에서 반환 값과 남은 항목을 함께 기록해 보자. name이 null인 경우를 별도로 방어하는 코드는 여기에는 없다. 저장 파일 반영이나 네트워크 동기화까지 이 함수가 처리한다고 가정하지 말고, 결과를 받은 호출자가 뒤에 무엇을 하는지 따로 추적한다.

== 10. 접속 로딩을 끝내고 입력 복구하기

Planet Crafter · MultiplayerJoinCodeMenu.cs · 162–173행. \[S10\]

```csharp
private void StopLoadingIcon()
{
  if (this.loadingIconDisplayer.gameObject.activeSelf)
  {
    this.loadingIconDisplayer.gameObject.SetActive(false);
    this.joinButtonText.gameObject.SetActive(true);
    this.loadingIconDisplayer.StopLoading();
  }
  this.isJoining = false;
  UIInputController.EnableInput();
  this.inputMap.Enable();
}
```

#strong[기능 설명.]; 이 함수는 접속 메뉴의 로딩 표시와 입력 상태를 정리한다. 로딩 아이콘의 gameObject가 activeSelf라면 아이콘을 끄고 버튼 텍스트를 켜며 StopLoading을 호출한다. 이 조건 블록 뒤에서는 isJoining을 false로 바꾸고 UI 입력과 inputMap을 활성화한다. 보이는 로딩 표시와 사용자의 조작 가능 상태를 함께 복구하는 종료 경로다.

#strong[처리에서 읽을 점.]; 조건 안과 밖의 책임은 다르다. 아이콘이 이미 비활성 상태여도 isJoining 초기화와 두 입력 활성화 호출은 수행된다. 반면 버튼 텍스트를 켜는 동작과 StopLoading 호출은 이 경우 건너뛴다. 그러므로 이 함수를 어떤 상태에서 불러도 모든 UI 요소를 같은 값으로 강제하는 초기화라고 설명할 수는 없다. 특히 버튼 텍스트가 다른 이유로 꺼져 있었다면 조건 블록에 들어가는지 함께 확인해야 한다.

#strong[의존성과 확인 과제.]; 주변 153–159행의 시작 함수는 isJoining을 켜고 버튼 텍스트와 로딩 아이콘의 표시를 바꾼다. 시작과 종료의 쌍을 함께 읽으면 입력 잠금이 풀리지 않는 문제를 조사할 지점을 찾을 수 있다. 편집 확인 과제로 아이콘 활성·비활성 두 상태에서 종료 함수를 호출해 버튼 텍스트, isJoining, 입력 맵 상태를 비교할 수 있다. 이 함수의 호출이 접속 성공 자체를 증명하는 것은 아니다.

== 다음 표본을 만들 때

이번 책은 10개 함수가 원문과 일치하는지, 코드 뒤의 설명을 읽기 편한지 살펴보는 시험본이다. 이후에는 같은 방식으로 특정 프로젝트, 기능 분류, 코드 길이를 지정할 수 있다. 표본의 수를 늘릴 때에도 출처 파일과 줄 범위, 원문 해시를 함께 유지해야 어떤 자료를 읽었는지 다시 확인할 수 있다.

원본 메서드 전체를 실었다는 사실과 프로젝트 전체의 실행을 검증했다는 사실은 구분한다. 반환 값과 필드 변경은 본문으로 읽을 수 있지만, 실제 화면·저장·네트워크 동작의 성공은 연결된 시스템에서 별도로 확인해야 한다. 앞의 로딩 종료 함수도 입력 복구를 요청하는 코드를 보여 줄 뿐 접속 결과를 판정하는 함수는 아니다. \[S10\]
