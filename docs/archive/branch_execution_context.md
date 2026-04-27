# Branch Execution Context Contract

## 목적

이 문서는 `build_branch_execution_context_messages()`가 execution agent 입력에 어떤 컨텍스트를 추가하는지 설명한다.

범위는 아래 route를 포함한다.

- `report_agent`
- `files_agent`
- `viz_agent`
- `sqldb_agent`
- `query_agent`
- `in_house_model_agent`
- `export_agent`

이 문서의 목표는 3가지다.

1. 현재 함수의 실제 동작을 정확히 설명한다.
2. `analysis_state.md`의 to-be 구조를 기준으로 branch context builder를 어떻게 바꿔야 할지 정의한다.
3. execution agent 입력에서 무엇을 포함하고 무엇을 제외해야 하는지 decision-complete하게 정리한다.

## 관련 문서

- state 계약: [analysis_state.md](/Users/gyungah/Jupyter/analytics_agent/docs/analysis_state.md)

## 현재 코드 기준 As-Is

현재 execution agent 입력은 두 단계로 조립된다.

1. `build_planner_step_input_messages()`
2. `build_branch_execution_context_messages()`

즉 현재 execution agent가 최종적으로 보는 입력은 아래 두 묶음의 합이다.

- `Current planner step`
- branch carry-forward context

### 현재 `build_branch_execution_context_messages()`가 읽는 값

공통으로 읽는 값:

- `execution.context_summary`
- `execution.review.feedback`
- `build_step_outputs_summary(state)`

route별 추가 입력:

- `sqldb_agent`, `query_agent`, `in_house_model_agent`
  - `semantic_extraction`
  - `auth_probe.summary`
  - `auth_probe.request_payload`
- `sqldb_agent`
  - `sql_reference_context`
- `report_agent`, `viz_agent`, `files_agent`, `export_agent`
  - 현재는 공통 summary 외 별도 route-specific 섹션 없음

현재 함수 본문은 실질적으로 아래 순서로 메시지를 만든다.

1. `Execution context summary:`
2. `Previous reviewer feedback:`
3. route별 추가 섹션
4. `Accumulated step outputs:`

현재 구현 예시:

```text
Execution context summary:
...

Previous reviewer feedback:
...

Semantic extraction:
...

SQL reference context:
...

Auth/API probe summary:
...

Auth/API probe payload:
...

Accumulated step outputs:
- step_index=0
- route=sqldb_agent
- objective=...
- expected_output=...
- status=passed
- text_output=...
```

## 현재 구조의 문제

현재 구조의 문제는 아래와 같다.

1. `Accumulated step outputs`가 raw step 상태 요약이라 너무 넓고 중복적이다.
2. `text_output` 중심 carry-forward 계약이 불분명하다.
3. `analysis_state.md`의 to-be 구조와 현재 branch context builder가 어긋난다.
4. branch prompt에 필요한 정보와 state dump 성격의 정보가 섞여 있다.
5. `typed_output` 기반 설명과 raw step summary가 나중 구현까지 끌고 갈 위험이 있다.

## 목표 To-Be 계약

목표 구조에서는 execution agent가 보는 입력 계약을 아래처럼 고정한다.

### 공통 입력 섹션

모든 execution agent 공통 입력:

1. `Current planner step`
2. `Execution context summary`
3. `Previous reviewer feedback`
4. `Previous passed step texts`

중요한 점:

- `Current planner step`은 `build_planner_step_input_messages()`가 제공한다.
- `build_branch_execution_context_messages()`는 그 뒤에 2~4번 섹션과 route별 추가 섹션을 붙인다.

### `Previous passed step texts` 규칙

`Previous passed step texts`는 아래 조건을 만족하는 step만 포함한다.

- `execution.step_outputs` 중 `status == passed`
- 현재 step 이전 항목만 포함

각 항목은 최소 아래 정보만 포함한다.

- `step_index`
- `route`
- `text_output`

포함하지 않는 것:

- `analysis_output`
- `artifacts`

즉 branch context builder는 이전 step 결과를 텍스트 carry-forward로만 전달한다.

## 공통 메시지 포맷

### `Execution context summary`

`Execution context summary:`는 `execution.context_summary`를 그대로 넣는다.

예시:

```text
Execution context summary:
현재까지의 분석 맥락 요약...
```

### `Previous reviewer feedback`

`Previous reviewer feedback:`는 `execution.review.feedback`를 그대로 넣는다.

예시:

```text
Previous reviewer feedback:
기간 기준을 더 명확히 설명할 것
```

### `Previous passed step texts`

예시:

```text
Previous passed step texts:
- [Step 0][sqldb_agent] 월별 매출 집계를 마쳤고 차트용 시계열 데이터가 준비되었다.
- [Step 1][viz_agent] 월별 매출은 1월부터 3월까지 증가 추세이며 line chart로 시각화했다.
```

## Route별 추가 섹션 규칙

### `sqldb_agent`

공통 섹션 외에 아래를 포함한다.

- `Semantic extraction`
- `SQL reference context`
- `Auth/API probe summary`
- `Auth/API probe payload`

### `query_agent`

공통 섹션 외에 아래를 포함한다.

- `Semantic extraction`
- `Auth/API probe summary`
- `Auth/API probe payload`

### `in_house_model_agent`

공통 섹션 외에 아래를 포함한다.

- `Semantic extraction`
- `Auth/API probe summary`
- `Auth/API probe payload`

### `report_agent`

- 공통 섹션만 사용한다.
- 특히 이전 passed step들의 `text_output`를 가장 중요한 carry-forward 입력으로 본다.

### `viz_agent`

- 공통 섹션만 사용한다.
- raw chart artifact는 branch prompt에 넣지 않는다.

### `files_agent`

- 공통 섹션만 사용한다.
- file artifact는 branch prompt에 넣지 않는다.

### `export_agent`

- 공통 섹션만 사용한다.
- export artifact는 branch prompt에 넣지 않는다.

## branch prompt에서 제거/축소할 것

아래는 제거 또는 축소 대상이다.

- `Accumulated step outputs:` 전체 raw summary
- `typed_output` 기반 설명
- artifact 관련 raw payload

즉 branch prompt는 "compact summary + reviewer feedback + previous passed text outputs + route-specific extras"로 좁혀야 한다.

## Implementation Delta

`build_branch_execution_context_messages()`는 아래 방향으로 바뀌어야 한다.

1. `build_step_outputs_summary()` 대신 `previous passed step text outputs` selector를 사용한다.
2. `execution.context_summary`는 유지하되 source of truth가 아니라 compact summary cache로 취급한다.
3. carry-forward 본문은 `text_output`, user-facing 본문은 `analysis_output` / `final_response`와 분리한다.
4. branch prompt에는 `analysis_output`과 `artifacts`를 넣지 않는다.

## Acceptance Criteria

이 문서가 만족해야 하는 기준은 아래와 같다.

1. 현재 함수의 실제 입력을 정확히 설명한다.
   - `context_summary`
   - reviewer feedback
   - raw accumulated step outputs
   - route-specific extras
2. 목표 구조에서 공통 섹션과 route별 섹션을 분리해 설명한다.
3. `report_agent`, `files_agent`, `viz_agent`, `sqldb_agent`, `query_agent`, `in_house_model_agent`, `export_agent`가 모두 포함된다.
4. 목표 계약에서 `Execution context summary`와 `Previous passed step texts`가 모두 들어간다고 명시한다.
5. 목표 계약에서 `analysis_output`과 `artifacts`는 branch prompt에 넣지 않는다고 명시한다.

## 핵심 원칙 한 줄 요약

```text
execution agent branch context는 context_summary와 previous passed step text_output만 carry-forward하고, analysis_output과 artifacts는 prompt에 넣지 않는다.
```
