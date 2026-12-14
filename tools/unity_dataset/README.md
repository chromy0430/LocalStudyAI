# Gemma 4 Unity 6000.3 Fine-Tuning Dataset Pipeline (Phase 3)

로컬에 인덱싱한 **Unity 6000.3 공식 문서 DB**(`unity_docs_6000.3.db`)와 Phase 2 **9개 MCP/C# Code Mode 도구 스키마**를 결합해, **Gemma 4 (E2B / E4B / 12B / 31B)** QLoRA 파인튜닝에 바로 사용할 수 있는 다국어(한국어 ~60% / 영어 ~40%) 멀티턴 Tool-Calling 학습 데이터셋을 생성합니다.

---

## 생성 산출물 (`E:\LocalStudyAI\datasets\gemma4_unity_6000.3\`)

| 파일 | 설명 |
| :--- | :--- |
| `tools_schema.json` | `unity_codemode_mcp.py`에서 추출한 9개 MCP 도구의 Hugging Face / Ollama 표준 JSON 스키마 |
| `system_prompt.txt` | `unity_agent_runner.py`와 100% 동일한 시스템 프롬프트 |
| `train.jsonl` | 전체 학습 스플릿 (~95%, `source_key` 기준 무누출 분할) |
| `val.jsonl` | 전체 검증 스플릿 (~5%, 5개 카테고리 및 한/영 계층화 분할) |
| `train_poc_1500.jsonl` | 로컬 RTX 3060 Ti(8 GB VRAM) `Gemma 4 E2B` 빠른 PoC 검증용 계층화 샘플 1,500건 |
| `dataset_stats.json` | 스플릿·카테고리·언어별 통계 및 문자 수/도구 호출 수 분포 |

---

## 5가지 데이터셋 카테고리

1. **`doc_grounded_api_coding`** — 공식 Scripting API 문서(1-hop `unity_docs_get` 및 2-hop `unity_docs_search` → `unity_docs_get`) 기반 Unity 6000.3 C# 구현 및 출처 인용
2. **`manual_workflow_guides`** — 공식 Manual 가이드(`unity_docs_search` / `unity_semantic_search` → `unity_docs_get`) 기반 단계별 설정 및 코드 가이드
3. **`editor_csharp_codemode`** — `unity_editor_status` → `unity_csharp_codemode`(`eval` / `run`, `dry_run` 사전 검증 포함) → `unity_workflow_action` / `unity_console_read` 에디터 자동화 + 미연결/모달 차단 안전 중단 에지 케이스
4. **`error_recovery_trajectories`** — Unity 6000.3 변경 API(`Rigidbody.linearVelocity`, `linearDamping`, `Object.FindObjectsByType`, URP RenderGraph `RecordRenderGraph`, `TryGetComponent` 등) 컴파일/런타임 오류 발생 시 문서 조회 후 자가 수정 루프
5. **`direct_unity6_qa`** — 도구 호출 없이 바로 답해야 하는 인라인 C# 코드 리뷰·리팩토링 및 아키텍처 질의응답 (+ `agent_sessions.jsonl` 실측 트레이스 자동 병합)

---

## 재빌드 및 엄격 검증 실행

```powershell
# 1. 데이터셋 생성 (~3초 소요)
& "E:\LocalStudyAI\.venv\Scripts\python.exe" -u "E:\LocalStudyAI\tools\unity_dataset\build_gemma4_dataset.py"

# 2. 스키마·턴 순서·도구 인자/enum·JSON·길이·무누출 검증
& "E:\LocalStudyAI\.venv\Scripts\python.exe" -u "E:\LocalStudyAI\tools\unity_dataset\validate_dataset.py"
```

---

## Phase 4 (Unsloth / TRL) 연동 예시

```python
import json
from datasets import load_dataset

tools = json.load(open(r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3\tools_schema.json", encoding="utf-8"))
ds = load_dataset("json", data_files={
    "train": r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3\train.jsonl",
    "validation": r"E:\LocalStudyAI\datasets\gemma4_unity_6000.3\val.jsonl",
})

def format_row(batch):
    return {
        "text": [
            tokenizer.apply_chat_template(
                msgs, tools=tools, tokenize=False, add_generation_prompt=False
            )
            for msgs in batch["messages"]
        ]
    }
```
