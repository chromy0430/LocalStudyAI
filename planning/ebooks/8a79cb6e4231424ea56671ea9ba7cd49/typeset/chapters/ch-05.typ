#import "../_style/theme.typ": *

#bf-chapter("데이터와 낚싯대", summary: [플레이어 데이터 준비와 종류별 객체 조회를 비교한다.])

== 07. 플레이어 데이터 패키지 준비하기

7DaysToDie · NetPackagePlayerData.cs · 19–25행. \[S7\]

```csharp
public NetPackagePlayerData Setup(EntityPlayer _player)
{
  this.playerDataFile = new PlayerDataFile();
  if ((Object) _player != (Object) null)
    this.playerDataFile.FromPlayer(_player);
  return this;
}
```

#strong[기능 설명.]; 이 함수는 NetPackagePlayerData 객체에 PlayerDataFile을 새로 준비한다. 호출될 때마다 새 PlayerDataFile을 만들고, \_player가 유효하면 FromPlayer로 값을 채운다. 그 뒤에는 this를 반환한다. 호출자가 설정한 패키지 객체를 이어서 사용할 수 있는 형태다. 이 발췌는 데이터 준비 단계이며, 본문 안에 전송을 실행하는 호출은 없다.

#strong[처리에서 읽을 점.]; null인 플레이어를 전달했을 때도 첫 번째 생성은 수행된다. 이때 FromPlayer는 호출되지 않으므로 새 데이터 객체가 남는 흐름이다. 또한 매번 필드를 새 객체로 바꾸기 때문에 이전 playerDataFile을 그대로 이어 쓰는 처리와 다르다. 어느 데이터가 실제로 복사되는지는 PlayerDataFile.FromPlayer의 구현을 봐야 한다. 이 코드만으로 플레이어의 모든 상태가 빠짐없이 저장된다고 주장하지 않는다.

#strong[의존성과 확인 과제.]; 같은 파일의 read와 write는 직렬화 경로이고 ProcessPackage는 ID 검사 뒤 저장을 요청한다. Setup과 구분해서 읽는다. 편집 확인 과제로 유효한 플레이어와 null 입력에서 새 데이터 객체의 생성 여부와 반환 객체를 비교할 수 있다.

== 08. 아이템 종류에 맞는 낚싯대 찾기

Luma Island\_2 · PlayerFishingSync.cs · 15–23행. \[S8\]

```csharp
public FishingRod GetLocalRod(InventoryItem item)
{
  foreach (FishingRod fishingRod in this.m_fishingRods)
  {
    if (fishingRod.ItemType == item.type)
      return fishingRod;
  }
  return (FishingRod) null;
}
```

#strong[기능 설명.]; 이 함수는 전달받은 아이템에 대응하는 로컬 FishingRod를 찾는다. m\_fishingRods를 앞에서부터 순회하며 각 낚싯대의 ItemType과 item.type을 비교한다. 일치하는 첫 객체를 찾으면 즉시 반환한다. 끝까지 일치 항목이 없으면 null을 반환한다. 새로운 낚싯대 생성이나 장비 업그레이드 계산은 이 본문에 없다.

#strong[처리에서 읽을 점.]; 아이템 인스턴스 자체가 아니라 type을 기준으로 비교한다는 점을 눈여겨보자. 서로 다른 아이템 객체라도 type 비교 결과가 같다면 이 함수는 같은 조건을 통과할 수 있다. 일치하는 낚싯대가 여러 개 있으면 배열에서 먼저 나온 항목이 선택된다. 모든 일치 항목을 모으는 기능이나 가장 높은 등급을 고르는 정렬은 없다. 결과가 없을 때 null이 반환된다는 약속은 호출하는 쪽의 처리와 연결해서 읽어야 한다.

#strong[의존성과 확인 과제.]; 배열과 각 요소, item의 유효성 검사는 본문에 없다. 초기화와 호출 조건을 함께 확인해야 한다. 편집 확인 과제로 첫 항목 일치, 뒤 항목 일치, 불일치의 반환 값을 비교할 수 있다. 캐스팅 실행과 이 함수의 객체 조회는 구분한다.
