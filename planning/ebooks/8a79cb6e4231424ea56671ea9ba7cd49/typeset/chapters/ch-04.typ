#import "../_style/theme.typ": *

#bf-chapter("입력과 작물 목록", summary: [입력 모드별 반환과 여러 작물 목록의 관계를 살핀다.])

== 05. 마우스 이탈과 게임패드 표시 구분하기

Graveyard Keeper · TechTreeGUIItem.cs · 153–159행. \[S5\]

```csharp
public void OnMouseOuted()
{
  if (BaseGUI.for_gamepad)
    return;
  this.gamepad_frame.Deactivate();
  this._on_out_call_frame = Time.frameCount;
}
```

#strong[기능 설명.]; 기술 트리 항목에서 마우스 이탈 시 호출되는 함수다. BaseGUI.for\_gamepad가 참이면 즉시 반환한다. 마우스 경로에서는 gamepad\_frame을 비활성화하고, 현재 Time.frameCount를 \_on\_out\_call\_frame에 기록한다. 입력 방식에 따라 같은 이탈 이벤트를 서로 다르게 다루는 사례다. 프레임을 기록하는 행은 표시를 끄는 행과 다른 역할을 갖는다.

#strong[처리에서 읽을 점.]; 이 함수의 핵심은 이벤트가 발생했다는 사실만으로 모든 표시를 끄지 않는다는 점이다. 게임패드 모드에서는 두 번째 단계로 넘어가지 않으므로 프레임 값도 여기서 갱신되지 않는다. 마우스 모드에서는 표시 변경 후에 프레임 번호를 저장한다. 이 순서는 원문에서 직접 확인된다. 다만 저장된 프레임 번호를 다른 곳에서 어떻게 쓰는지는 해당 필드를 읽는 부분까지 추적해야 알 수 있다.

#strong[의존성과 확인 과제.]; 따라서 이 코드만으로 몇 프레임 동안 입력을 막는다거나, 특정 애니메이션을 지연한다고 설명하지 않는다. 여기서는 이탈이 처리된 프레임을 저장한다는 범위까지 확인할 수 있다. 편집 확인 과제로 두 입력 모드에서 함수 호출 전후의 프레임 필드와 표시 상태를 각각 적어 보자. gamepad\_frame 참조가 준비되어 있다는 전제도 확인해야 한다. 짧은 함수에서도 조기 반환이 어떤 부수 효과를 함께 생략하는지 읽는 것이 중요하다.

== 06. 부패 작물을 중복 없이 목록에 넣기

Farthest Frontier · CropGroup.cs · 264–271행. \[S6\]

```csharp
private void AddRottingCrop(Crop crop)
{
  if (this.rottingCrops.Contains(crop))
    return;
  this.rottingCrops.Add(crop);
  this.unusedCrops.Remove(crop);
  this.usedCrops.Add(crop);
}
```

#strong[기능 설명.]; 이 함수는 Crop을 부패 작물 목록에 등록하면서 사용 여부 목록도 함께 갱신한다. 먼저 rottingCrops에 같은 crop이 있는지 검사한다. 이미 있으면 반환한다. 없으면 부패 목록에 추가하고 unusedCrops에서는 제거한 뒤 usedCrops에 추가한다. 하나의 작물 객체를 서로 다른 분류 목록에서 관리하는 흐름이다.

#strong[처리에서 읽을 점.]; 조건의 범위는 정확하게 읽어야 한다. 중복 검사는 rottingCrops에 대해서만 수행된다. 이 함수가 usedCrops의 모든 중복까지 제거하거나, 원래 목록들의 불일치를 복구하는 것은 아니다. 이미 부패 목록에 들어 있는 객체로 다시 호출하면 나머지 두 목록도 수정하지 않고 끝낸다. 따라서 이 함수를 목록 전체를 정규화하는 처리로 설명하는 것은 본문이 보장하는 범위를 넘어선다.

#strong[의존성과 확인 과제.]; 주변 273–277행에는 부패 목록과 사용 목록에서 빼고 미사용 목록에 넣는 반대 방향의 함수가 있다. 등록과 해제의 쌍을 함께 보면 목록 사이의 관계를 파악할 수 있다. 편집 확인 과제로 처음 등록한 경우와 같은 객체를 다시 전달한 경우의 세 목록 개수를 비교할 수 있다. 작물의 시각 효과나 부패 진행 수치 자체를 이 함수가 계산하는 것은 아니다. 객체 상태와 분류 목록을 변경하는 책임을 구분해서 읽는다.
