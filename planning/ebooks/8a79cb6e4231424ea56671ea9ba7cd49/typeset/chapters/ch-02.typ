#import "../_style/theme.typ": *

#bf-chapter("충격과 전투 표적", summary: [힘의 누적과 표적 변경에서 이벤트와 실제 변경을 구분한다.])

== 01. 폭발 충격을 이동량에 누적하기

Planet Crafter · ExplodedForceToCharacterController.cs · 36–43행. \[S1\]

```csharp
private void AddImpact(Vector3 dir, float force)
{
  dir = (Vector3) math.normalize((float3) dir);
  if ((double) dir.y < 0.0)
    dir.y = -dir.y;
  this.impact += dir * force / this._mass;
  this.enabled = true;
}
```

#strong[기능 설명.]; 이 함수는 방향과 힘을 받아 impact에 이동 영향을 누적한다. 먼저 방향을 정규화하고, 방향의 Y가 음수라면 부호를 뒤집는다. 그러므로 아래로 향하는 성분은 위로 향하게 바뀌지만, 수평 방향은 그대로 남는다. 이어 방향에 force를 곱하고 \_mass로 나눈 값을 기존 impact에 더한다. 마지막 enabled 설정은 이 컴포넌트가 다시 갱신될 수 있도록 켜는 동작이다.

#strong[처리에서 읽을 점.]; 눈여겨볼 부분은 대입이 아닌 +=다. 앞서 들어온 영향이 남아 있다면 새 값이 합쳐진다. 이 함수 자체에서 CharacterController를 움직이지는 않는다. 같은 파일의 Update는 impact가 일정 크기보다 클 때 CharacterController.Move를 호출하고 값을 줄이며, 작아지면 컴포넌트를 끈다. 이 주변 흐름은 원문 45–53행에서 확인할 수 있다. 힘을 저장하는 단계와 실제 이동에 쓰는 단계가 나뉘어 있는 구조다.

#strong[의존성과 확인 과제.]; 의존 객체는 impact, \_mass, CharacterController다. 영벡터 정규화와 0인 질량에 대한 방어는 이 함수에 없다. 호출 경로에서 입력 조건을 확인해야 한다. 편집 확인 과제로 같은 방향을 두 번 전달했을 때의 누적 값과 아래 방향의 Y 부호를 비교할 수 있다.

== 02. 선택한 전투원의 표적만 표시하기

Going Medieval · CombatTargetIndicatorManager.cs · 84–95행. \[S2\]

```csharp
private void PreferedTargetUpdated(
  IDamageDealAgent deal,
  IDamageTakingAgent newTarget,
  IDamageTakingAgent oldTarget)
{
  if (deal != this.selected)
    return;
  if (newTarget == null)
    this.HideIndicator();
  else
    this.ShowIndicator(newTarget);
}
```

#strong[기능 설명.]; 이 함수는 선호 표적이 바뀌었다는 통지를 받았을 때, 화면 표시를 현재 선택한 전투원에 맞추는 역할을 한다. 첫 조건에서 통지의 deal과 selected가 다르면 즉시 끝낸다. 같을 때만 newTarget을 검사하여, 표적이 없으면 표시를 숨기고 표적이 있으면 그 대상을 표시한다. 함수의 결과는 피해량이나 공격 실행이 아니라 인디케이터의 갱신이다.

#strong[처리에서 읽을 점.]; 순서를 바꾸어 읽으면 첫 조건의 목적이 분명해진다. 모든 전투원의 표적 변경을 그대로 표시한다면, 사용자가 보고 있지 않은 다른 전투원의 이벤트도 화면을 바꿀 수 있다. 이 코드는 selected와 일치하는 이벤트만 통과시킨다. oldTarget 매개변수는 선언되어 있지만 함수 본문에서는 사용하지 않는다. 이전 표적에서 새 표적으로 보간하거나 이전 대상의 자원을 정리하는 동작이 이 함수에 있다고 해석하지 않는다.
