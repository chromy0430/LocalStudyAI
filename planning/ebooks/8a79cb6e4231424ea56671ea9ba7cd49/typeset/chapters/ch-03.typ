#import "../_style/theme.typ": *

#bf-chapter("패널과 우선순위", summary: [팝업 닫기와 작업 우선순위 표시의 조건을 읽는다.])

== 03. 작물 선택 팝업과 연관 패널 닫기

Farthest Frontier · UICropInfoScheduleBar.cs · 153–159행. \[S3\]

```csharp
public void TurnOffSelectionPopup()
{
  this.selectionPopup.SetActive(false);
  if (!((Object) this.cropSummary != (Object) null))
    return;
  this.cropSummary.CloseChoicePanel();
}
```

#strong[기능 설명.]; 작물 일정 막대의 선택 팝업을 닫는 함수다. 첫 줄에서 selectionPopup을 비활성화하고, cropSummary가 유효한지 검사한다. 유효하지 않으면 그 자리에서 끝내며, 유효하면 CloseChoicePanel을 호출한다. 하나의 클릭으로 보이는 팝업과 관련 선택 패널을 함께 정리하는 구조다. 함수 이름만 보면 단순한 숨김 처리처럼 보이지만 연관 객체에 보내는 종료 통지도 포함된다.

#strong[처리에서 읽을 점.]; 여기서 null 검사보다 앞선 동작과 뒤의 동작을 구분해야 한다. cropSummary가 없어도 selectionPopup을 끄는 첫 동작은 이미 수행된다. 반면 selectionPopup 자체가 유효한지 검사하는 조건은 이 본문에 없다. 따라서 두 참조를 같은 수준으로 방어한다고 설명할 수는 없다. 원문 특유의 Object 캐스팅과 부정 조건은 그대로 발췌했다. 설명에서는 이를 cropSummary가 없으면 반환하는 흐름으로 풀어 읽었다.

#strong[의존성과 확인 과제.]; 주변 145–150행에는 팝업과 선택 패널을 여는 반대 동작이 있다. 편집 확인 과제로 cropSummary 유무에 따른 종료 결과를 비교할 수 있다. 팝업 종료와 작물 일정 삭제는 다른 일이며, 이 함수에는 일정 데이터를 수정하는 처리가 없다.

== 04. 작업 우선순위를 선택 이미지에 반영하기

Going Medieval · JobSkillLayoutItemView.cs · 77–83행. \[S4\]

```csharp
public void SetPriority(int priority)
{
  this.currentPriority = (JobPriorities) priority;
  for (int index = 0; index < this.priorityImages.Length; ++index)
    this.priorityImages[index].SetActive(index == priority);
  this.UpdateTooltipData();
}
```

#strong[기능 설명.]; 정수 priority를 받아 현재 우선순위 필드와 선택 표시를 갱신하는 함수다. 먼저 JobPriorities로 캐스팅하여 currentPriority에 저장한다. 이후 priorityImages의 모든 요소를 돌며 인덱스가 priority와 같은 것만 활성화한다. 마지막에는 UpdateTooltipData를 호출하여 툴팁 갱신을 요청한다. 필드 저장, 시각 표시, 보조 설명의 순서로 화면 상태를 맞춘다.

#strong[처리에서 읽을 점.]; 코드가 priorityImages\[priority\]를 직접 읽는 방식은 아니라는 점도 중요하다. 배열을 전체 순회하면서 비교하므로, priority와 같은 인덱스가 없다면 모든 이미지가 꺼지는 흐름이 된다. 그렇다고 임의의 정수가 정상적인 우선순위라는 뜻은 아니다. 열거형의 유효 범위 확인이나 priorityImages 요소의 null 확인은 이 함수에 나타나지 않는다. 저장된 열거형 값과 화면에서 선택된 이미지가 모두 타당한지는 별도로 확인해야 한다.

#strong[의존성과 확인 과제.]; 이 함수에서 확인되는 변경은 뷰의 필드와 표시다. 작업 시스템의 우선순위가 영구 저장된다고 단정하지 않는다. 편집 확인 과제로 범위 안팎의 값을 전달하여 켜지는 이미지 수와 툴팁 갱신을 비교할 수 있다.
