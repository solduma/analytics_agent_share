# Analysis Execution State Orchestration (AS-IS + TO-BE)

## 목적
- 현재 analysis orchestration 동작을 코드 기준(AS-IS)으로 정확히 기록한다.
- `execution.step_outputs` 중심의 상태 흐름과 프롬프트 조립 경로를 명확히 구분한다.
- 합의된 운영 정책(상태 최소화, 중복 최소화)을 TO-BE로 정리한다.

## 기준 스키마 (현재/목표 공통)

```json
{
  "execution": {
    "context_summary": "...",
    "latest_step_index": 1,
    "step_outputs": [
      {
        "step_index": 0,
        "route": "sqldb_agent",
        "objective": "...",
        "expected_output": "...",
        "text_output": "...",
        "artifacts": {
          "sqldb": [],
          "chartjs": [],
          "query": [],
          "file": [],
          "export": [],
          "in_house": []
        },
        "status": "passed"
      }
    ],
    "review": {
      "feedback": "...",
      "passed": false,
      "retry_count": 0,
      "retry_step_index": 0,
      "escalation_reason": "",
      "transition_reason": ""
    }
  }
}
```

---

## 1) AS-IS 역할 분리 (코드 기준)

### `execution.step_outputs` = source of truth
- step 결과의 원본은 `execution.step_outputs[]`다.
- 각 step는 `text_output`, `artifacts`, `status`를 가진다.

### execution agent
- 현재 step 결과를 생성한다.
- write:
  - `step_outputs[current_step] = {text_output, artifacts, status:draft}`
  - `latest_step_index`
- `artifacts`는 각 worker가 생성하고, 공통 정규화는 `build_route_artifacts_for_step()`가 담당한다.

### synthesize_reviewer + wrapper
- reviewer 노드는 step 충분성(pass/retry)을 판단한다.
- wrapper는 상태를 확정한다.
  - `status` 승격(`draft -> passed`)
  - `execution.review` 갱신
  - `execution.context_summary` 재생성
  - `planner.current_step_index` 이동
  - `latest_step_index` 갱신 규칙:
    - pass면 현재 step index
    - retry면 기존 `latest_step_index` 유지

### 다음 worker agent
- planner의 현재 step + 확정된 execution 상태를 입력으로 받아 다음 step을 수행한다.

---

## 2) AS-IS 실행 흐름

1. execution agent 실행
2. `step_outputs[current_step]` draft 기록
3. `synthesize_reviewer` 실행
4. reviewer가 pass/retry 판단
5. wrapper가 `status/review/context_summary/planner index` 확정
6. 다음 worker가 갱신된 상태를 읽고 실행

---

## 3) AS-IS 프롬프트 조립

### A. `context_summary` 생성/저장
- 생성 위치: reviewer wrapper (`_synthesize_reviewer_wrapper_node`)
- 생성 함수: `build_analysis_context_summary()`
- 생성 시점: 매 step review 확정 직후
- 코드 참조:
  - [_synthesize_reviewer_wrapper_node](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/graph.py#L134)
  - [build_analysis_context_summary](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L972)

저장되는 값:
- `execution.context_summary`
- `execution.review`
- `execution.step_outputs[].status`

저장되지 않는 값:
- worker 호출 직전 조립되는 `input_messages`

핵심:
- `context_summary`는 append(concat)가 아니라 매번 재생성된다.
- source of truth는 항상 `execution.step_outputs`다.

`build_analysis_context_summary()` 구성:
1. `Current skill route`
2. `Latest step output`
- 현재 step의 `text_output` 우선
- 없으면 최신 passed step의 `text_output`
3. `Accumulated step outputs`
- `build_step_outputs_summary(include_text_output=False)` 결과
- step별 `step_index/route/objective/expected_output/status`
- `chart_count`는 해당 step에 차트가 있을 때만 조건부 포함

예시:

```text
Current skill route: sqldb_agent

Latest step output:
2024 Q1 월별 매출 집계 완료.

Accumulated step outputs:
- step_index=0
- route=sqldb_agent
- objective=...
- expected_output=...
- status=passed
```

### B. worker 입력 조립 순서
모든 execution worker는 아래 순서로 입력을 만든다.

1. `build_planner_step_input_messages()`
- `SystemMessage(system_prompt)`
- `Current planner step`
- `Referenced history inputs` (있을 때)

2. `build_branch_execution_context_messages()`
- `Execution context summary` (`execution.context_summary`)
- `Previous reviewer feedback` (`execution.review.feedback`)
- `Previous passed step texts` (현재 step 이전 passed step의 `text_output`)
- branch별 보조 문맥

branch 선택 규칙:
- `routing.selected_branch` 우선
- 없으면 current planner step의 `route` 사용
- 코드 참조:
  - [build_planner_step_input_messages](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L1061)
  - [build_branch_execution_context_messages](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L1066)

### C. branch별 차이

`query_agent`
- 공통 + `Semantic extraction`, `Auth/API probe summary`, `Auth/API probe payload`

`sqldb_agent`
- 공통 + `Semantic extraction`, `SQL reference context`, `Auth/API probe summary`, `Auth/API probe payload`

`viz_agent`
- 1차 텍스트 생성: 공통 블록
- 2차 차트 생성: `generate_chart_config(history_messages + build_current_turn_messages(state))`
- 차트 생성 경로는 `execution.context_summary`를 직접 주입하지 않는다.

### D. `build_branch_execution_context_messages()` 프롬프트 예시

```text
Execution context summary:
Current skill route: sqldb_agent

Latest step output:
2024 Q1 월별 매출 집계 완료.

Accumulated step outputs:
- step_index=0
- route=sqldb_agent
- objective=월별 매출 집계
- expected_output=월별 합계 표
- status=passed

Previous reviewer feedback:
기간 조건은 명확히 유지할 것

Previous passed step texts:
- [Step 0][sqldb_agent] 2024 Q1 월별 매출 집계를 완료했다.
```

### E. `context_summary` 사용 지점
1. 다음 worker LLM 입력
- `build_branch_execution_context_messages()`에서 `Execution context summary`로 주입
- 코드 참조:
  - [build_branch_execution_context_messages](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L1066)

2. 직접 사용하지 않는 곳
- `viz_agent` 2차 차트 생성 호출
- `build_fallback_context_messages()`
- `build_governance_context_messages()`
- 코드 참조:
  - [build_fallback_context_messages](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L1256)
  - [build_governance_context_messages](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/tools/node_utils.py#L1315)

### F. Execution Agent Output Contract (AS-IS)
현재 구현에는 "모든 worker에 공통으로 주입되는 단일 계약 프롬프트"가 없다.
대신 아래 3개 레이어 조합으로 출력 형식을 관리한다.

1. 노드별 시스템 프롬프트
- 각 worker가 자신의 prompt(`nodes.*`)를 사용

2. 실행 컨텍스트 조립
- `build_branch_execution_context_messages()`가 carry-forward 문맥 주입

3. 상태 기록 시 정규화
- `text_output`: `_normalize_step_text_output()`로 정규화, 빈값은 `"(empty)"`
- `artifacts`: `_normalize_step_artifacts()`로 6개 bucket(list[dict]) 정규화
- `build_route_artifacts_for_step()` route별 payload 생성
  - `viz`: `chartjs`
  - `sqldb`: 코드펜스/표 파싱 -> `sqldb`
  - `code`: 코드펜스 파싱 -> `code`
  - `report/file/export/in_house`: 기본 빈 배열

정리:
- AS-IS는 "단일 계약 프롬프트 강제"가 아니라 "노드 프롬프트 + 후처리 정규화" 방식이다.

---

## 4) 운영 고정 (현재 합의)

1. 상태 최소화
- 유지: `execution.step_outputs`, `execution.review`, `execution.context_summary`, `execution.latest_step_index`
- 별도 보조 상태 필드는 추가로 도입하지 않는다.

2. artifact 판단 원칙
- artifact는 각 worker가 자기 step output에 기록한다.
- 다음 step 전달 판단은 기존 planner step + execution state 기반으로 prompt assembly 시점에 수행한다.

3. multi-artifact 정책
- 현재는 별도 selection 로직을 우선 도입하지 않는다.
- planner step 분할 + text carry-forward를 기본으로 운영한다.

---

## 5) TO-BE (현재 운영 가이드라인)

이 섹션의 TO-BE는 "새 구조 제안"이 아니라, 현재 구현을 안정적으로 유지하기 위한 운영 기준이다.

### A. 상태 계약 유지
- source of truth는 `execution.step_outputs`로 고정한다.
- `execution`은 `context_summary`, `latest_step_index`, `step_outputs`, `review`만 사용한다.
- 별도 보조 상태(`*_handoff`, `*_append` 등)는 추가하지 않는다.

### B. reviewer/wrapper 역할 분리 유지
- reviewer 노드는 현재 step 결과의 충분성(`passed`)과 피드백(`feedback`) 판단을 생성한다.
- retry 횟수, transition/escalation 확정, step status 승격(`draft -> passed`)은 wrapper에서 수행한다.
- `context_summary` 재생성도 wrapper 책임으로 유지한다.

### C. context/prompt 조립 기준 유지
- worker 입력은 항상 `build_planner_step_input_messages()` + `build_branch_execution_context_messages()` 순서로 조립한다.
- `context_summary`는 carry-forward 캐시로만 사용한다.
- reviewer 피드백은 `Previous reviewer feedback` 섹션으로 별도 주입한다.
- 이전 step 전달 본문은 passed step의 `text_output`만 사용한다.

### D. artifacts 전달 기준 유지
- artifacts는 각 worker가 자신의 step output에만 기록한다.
- 기본 원칙은 "다음 step prompt에 artifacts 원문 미주입"이다.
- 필요한 경우에도 기존 planner step + execution state 기준으로 prompt assembly 시점에 판단한다.

### E. Output contract 운영 기준
- `text_output`은 사람-readable 단일 대표 결과로 유지한다.
- `artifacts`는 6개 bucket의 구조 데이터만 기록한다.
- route별 현재 구현 기준:
  - `sqldb`: SQL code fence/markdown table 파싱 결과
  - `chartjs`: `{title, config, filtered_by}`
  - `code`: `{language, content}`
  - `file/export/in_house`: 기본 빈 배열

---

## 6) worker별 artifacts 구조 (현재 구현 기준)
- `sqldb`: `{type, language, content}` 또는 `{type, markdown}`
- `chartjs`: `{title, config, filtered_by}`
- `code`: `{language, content}`
- `file/export/in_house`: 기본 빈 배열

---

## 결론
- 현재 구조는 `execution.step_outputs` 중심으로 올바르게 동작한다.
- 핵심은 새 상태 추가가 아니라 역할 경계와 문맥 주입 경로를 명확히 유지하는 것이다.
- source of truth는 `execution.step_outputs`이며, `context_summary`는 carry-forward 캐시다.
