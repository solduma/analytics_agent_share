# Graph Node State Contract

## 개요

이 문서는 현재 메인 그래프 구현을 기준으로 각 노드가 어떤 `GraphState`를 읽고, 어떤 helper로 입력 메시지를 만들고, 어떤 상태를 직접 또는 wrapper를 통해 확정하는지 정리한다.

- source of truth
  - `packages/core/src/analytics_agent_core/state.py`
  - `packages/worker/src/analytics_agent_worker/agent/graph.py`
  - `packages/worker/src/analytics_agent_worker/agent/nodes/*.py`
  - `packages/worker/src/analytics_agent_worker/tools/node_utils.py`
  - `docs/analysis_state.md` (analysis execution/reviewer state canonical 계약)
- 범위
  - 현재 메인 그래프만 포함
  - 과거 문서에 있던 다른 그래프 구조 설명은 포함하지 않음
- 기준 원칙
  - inline 주석보다 실제 `add_node`, `add_edge`, wrapper, helper 함수 동작을 우선한다
  - “노드가 직접 쓰는 상태”와 “wrapper가 후처리로 확정하는 상태”를 구분해 적는다

현재 메인 그래프의 실제 흐름은 아래와 같다.

```text
START
-> history_loader
-> preflight_guardrail
-> [interrupt -> history_saver]
-> requirements_segmenter_agent
-> planner_agent
-> [sufficient_info=false -> history_saver]
-> skill_router
-> [report_agent | files_agent | export_agent | viz_agent | semantic_extractor]
-> auth_check
-> [authorized gated branch | denied -> history_saver]
-> synthesize_reviewer
-> [retry_same_step -> skill_router
    | advance_to_next_step -> skill_router
    | review_retry_exhausted -> fallback_agent
    | plan_completed/pass -> governance_pii_checker_agent]
-> history_saver
-> END
```

## GraphState 요약

공유 상태 정의는 `state.py`의 `GraphState`가 기준이다.

### Top-level key

| key | 의미 |
|---|---|
| `messages` | LangGraph 런타임 메시지 버퍼. `add_messages`로 append 누적된다. |
| `history_messages` | DB에서 불러온 이전 턴 대화 히스토리. |
| `sanitized_messages` | 현재 턴 사용자 입력의 안전 버전. guardrail 이후 LLM 입력과 저장에 사용된다. |
| `final_response` | 현재까지 계산된 최종 응답 후보 텍스트. |
| `display_response` | 사용자에게 최종 표시할 텍스트. 기본 정책은 `display_response == final_response`. |
| `requirement_segments` | 현재 요청을 실행 단위로 쪼갠 구조화 결과. |
| `semantic_extraction` | gated branch용 구조화 semantic 결과 JSON 문자열. |
| `planner` | planner 판단과 step 계획을 담는 nested state. |
| `routing` | 현재 branch 선택, auth 상태, history_saver 직전 종료 성격을 담는 nested state. |
| `auth_probe` | gated branch 실행 전 최소 호출 스캐폴딩 결과. |
| `sql_reference_context` | SQL branch 보조 컨텍스트용 키. 현재 메인 그래프에서는 helper가 읽을 수만 있고 이 그래프 내에서는 별도 갱신하지 않는다. |
| `execution` | 실행 누적 상태. `context_summary`, `latest_skill_output`, `latest_step_index`, `step_outputs[]`, `review`를 담는다. |
| `governance` | 최종 응답 거버넌스 점검 결과. |
| `skip_history_save` | history 저장을 생략할지 여부. |
| `guardrail_action` | preflight 결과. `"proceed"` 또는 `"interrupt"`. |
| `user_id`, `department_id`, `run_id`, `thread_id` | 요청 식별자. |
| `run_total_tokens` | 전체 실행 누적 토큰 수. |
| `suggested_questions` | `history_saver`가 생성한 후속 질문 후보. |

### `planner`

| field | 의미 |
|---|---|
| `analysis_plan` | planner 출력 전체를 그래프 소비용으로 정규화한 요약 문자열 |
| `plan` | `PlannerPlanStep` 목록 |
| `sufficient_info` | 현재 정보만으로 실행 가능한지 여부 |
| `data_readiness` | 정보 준비 상태 설명 |
| `followup_message` | 정보가 부족할 때 사용자에게 보낼 후속 질문 안내 |
| `current_step_index` | 현재 실행 또는 검토 중인 step index |

### `routing`

| field | 의미 |
|---|---|
| `selected_branch` | 현재 step이 선택한 실제 branch |
| `skill_route` | auth gating 대상 route alias |
| `rationale` | planner step의 branch 선택 근거 |
| `auth_status` | `authorized` 또는 `denied` |
| `post_history_destination` | history_saver 직전 종료 성격 구분값 |

### `auth_probe`

| field | 의미 |
|---|---|
| `branch` | probe 대상 branch |
| `provider_type` | datasource/backend/model 타입 |
| `checked_via_api` | 실제 API를 호출했는지 여부. 현재 구현은 scaffold만 만들므로 대체로 `False` |
| `ready` | 최소 실행 준비 여부 |
| `summary` | probe 결과 요약 |
| `request_payload` | 후속 branch에 넘길 최소 payload scaffold |

### `execution`

| field | 의미 |
|---|---|
| `context_summary` | reviewer와 downstream branch가 참조하는 누적 실행 요약 |
| `latest_skill_output` | 가장 최근 실행 branch가 생성한 텍스트 출력 |
| `latest_step_index` | 가장 최근 branch가 갱신한 planner step index |
| `step_outputs` | step 단위 누적 산출물 목록 |
| `review` | reviewer 상태 |

`execution.step_outputs[]` 항목은 아래 스키마를 따른다.

| field | 의미 |
|---|---|
| `step_index` | planner step index |
| `route` | step의 route |
| `objective` | planner가 정의한 해당 step 목적 |
| `expected_output` | planner가 기대한 결과 |
| `text_output` | 해당 step이 만든 텍스트 결과 |
| `analysis_output` | 사용자 본문 후보 텍스트 |
| `artifacts` | route-owned 구조화 산출물 (`sqldb`, `chartjs`, `code`, `file`, `export`, `in_house`) |
| `status` | `draft` 또는 `passed` |

`execution.review`는 아래 값을 가진다.

| field | 의미 |
|---|---|
| `feedback` | reviewer 피드백 |
| `passed` | 현재 step 초안 통과 여부 |
| `retry_count` | 같은 step에 대한 누적 재검토 횟수 |
| `retry_step_index` | retry count가 연결되는 step index |
| `escalation_reason` | fallback으로 전환된 이유 |
| `transition_reason` | `retry_same_step`, `advance_to_next_step`, `review_retry_exhausted`, `plan_completed` 중 하나 |

### `governance`

| field | 의미 |
|---|---|
| `passed` | 최종 응답이 거버넌스를 통과했는지 여부 |
| `feedback` | 거버넌스 판단 설명 |

## 상태 해석과 병합을 담당하는 helper

실제 노드 계약은 개별 node 파일뿐 아니라 `node_utils.py`의 helper가 많이 결정한다. 특히 아래 함수들이 문서상 중요한 계약이다.

### 상태 정규화 helper

| helper | 역할 |
|---|---|
| `get_planner_state()` | `planner` nested state에 기본값을 채워 읽는다. |
| `get_routing_state()` | `routing` nested state에 기본값을 채워 읽는다. |
| `get_auth_probe_state()` | `auth_probe` nested state에 기본값을 채워 읽는다. |
| `get_execution_state()` | `execution` 전체를 정규화해 읽는다. |
| `get_governance_state()` | `governance` nested state에 기본값을 채워 읽는다. |

### 부분 갱신 helper

| helper | 역할 |
|---|---|
| `build_planner_state_update()` | 기존 `planner`를 보존한 채 일부 필드만 갱신한 payload를 만든다. |
| `build_routing_state_update()` | 기존 `routing`을 보존한 채 일부 필드만 갱신한다. |
| `build_auth_probe_state_update()` | 기존 `auth_probe`를 보존한 채 일부 필드만 갱신한다. |
| `build_execution_state_update()` | 기존 `execution`을 보존한 채 일부 필드만 갱신한다. |
| `build_governance_state_update()` | 기존 `governance`를 보존한 채 일부 필드만 갱신한다. |

### 실행 누적 helper

| helper | 역할 |
|---|---|
| `upsert_current_execution_step_output()` | 현재 `planner.current_step_index` 기준으로 `execution.step_outputs[]`를 추가 또는 덮어쓴다. |
| `mark_execution_step_output_status()` | 특정 step output의 `status`를 `draft` 또는 `passed`로 바꾼다. |
| `build_step_outputs_summary()` | 누적 step output을 요약 문자열로 만든다. |
| `build_analysis_context_summary()` | reviewer wrapper가 이후 branch/reviewer/governance용 누적 요약을 재계산할 때 사용한다. |

### 최종 응답 해석 helper

`history_saver`와 `governance`는 최종 응답 후보를 아래 우선순위로 읽는다.

1. `display_response`
2. `final_response`
3. `execution.latest_skill_output`
4. `messages` 안의 가장 최근 AI message content

이 우선순위를 구현하는 함수가 `get_final_response_text()`다.

### 입력 메시지 builder

| helper | 역할 |
|---|---|
| `build_current_turn_messages()` | `sanitized_messages`만 반환한다. |
| `build_input_messages()` | `history_messages + sanitized_messages`를 합쳐 반환한다. |
| `build_planner_step_context_messages()` | 현재 planner step 설명과 참조 history를 `HumanMessage`로 조립한다. |
| `build_planner_step_input_messages()` | `SystemMessage + current planner step` 구조로 실행 branch 입력을 만든다. |
| `build_branch_execution_context_messages()` | 실행 누적 요약, reviewer feedback, semantic/auth_probe/step_outputs 요약을 branch 입력으로 덧붙인다. |
| `build_requirement_segment_context_messages()` | `requirement_segments`를 semantic extractor용 문자열로 만든다. |
| `build_synthesis_review_context_messages()` | 현재 step과 step output, retry 정보, 이전 output 요약을 reviewer 입력으로 만든다. |
| `build_final_synthesis_context_messages()` | 마지막 step 통과 후 최종 합성을 위한 누적 step output 입력을 만든다. |
| `build_fallback_context_messages()` | retry 초과 시 fallback용 blocked step 설명을 만든다. |
| `build_governance_context_messages()` | 최종 응답 텍스트만 거버넌스 검토 입력으로 만든다. |

## 노드별 계약

아래 순서는 실제 `graph.py` 흐름을 따른다.

### `history_loader`

- 구현: `nodes/history_loader.py`
- 읽는 state
  - `messages`
  - `thread_id`
  - 식별 로그용 `user_id`, `department_id`, `run_id`
- 입력 builder
  - 없음
- 직접 쓰는 state
  - `history_messages`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - 항상 다음 노드는 `preflight_guardrail`
- 비고
  - 현재 턴 마지막 메시지가 human이 아니거나 `thread_id`가 없으면 no-op로 끝난다.
  - `messages` 자체는 덮어쓰지 않는다.

### `preflight_guardrail`

- 구현: `nodes/preflight_guardrail.py`
- 읽는 state
  - `messages`
- 입력 builder
  - 없음
- 직접 쓰는 state
  - 항상 `sanitized_messages`
  - 항상 `guardrail_action`
  - interrupt 시 `messages`, `final_response`, `display_response`
- wrapper 추가 갱신
  - interrupt면 `routing.post_history_destination=guardrail_block`
- 분기 기준
  - `guardrail_action == "interrupt"`면 `history_saver`
  - 아니면 `requirements_segmenter_agent`
- 비고
  - 현재 턴 마지막 human message 하나만 검사한다.
  - interrupt일 때도 `sanitized_messages`에는 원문이 아니라 placeholder가 들어간다.

### `requirements_segmenter_agent`

- 구현: `nodes/requirements_segmenter_agent.py`
- 읽는 state
  - `sanitized_messages`
  - `history_messages`
  - `run_total_tokens`
- 입력 builder
  - `_build_segmenter_messages()`
- 직접 쓰는 state
  - `requirement_segments`
  - `run_total_tokens`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - 다음 노드는 항상 `planner_agent`
- 비고
  - history를 최근 몇 개만 display index로 보여준 뒤 실제 `history_messages` index로 다시 정규화한다.

### `planner_agent`

- 구현: `nodes/planner_agent.py`
- 읽는 state
  - `requirement_segments`
  - `sanitized_messages`
  - `history_messages`
  - `department_id`
  - 기존 `execution.review`
  - `run_total_tokens`
- 입력 builder
  - `_build_planner_messages()`
- 직접 쓰는 state
  - `planner.analysis_plan`
  - `planner.plan`
  - `planner.sufficient_info`
  - `planner.data_readiness`
  - `planner.followup_message`
  - `planner.current_step_index`
  - `execution.review`
  - `run_total_tokens`
- 정보 부족 시 추가로 쓰는 state
  - `routing.post_history_destination=planner_followup`
  - `final_response`
  - `messages`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - `planner.sufficient_info=true`면 `skill_router`
  - 아니면 `history_saver`
- 비고
  - 모든 requirement segment가 `assistant_response`를 참조하는 후속 요약이면 LLM 호출 없이 `report_agent` 단일 step shortcut을 만든다.

### `skill_router`

- 구현: `nodes/skill_router.py`
- 읽는 state
  - `planner.plan`
  - `planner.current_step_index`
- 입력 builder
  - 없음
- 직접 쓰는 state
  - `routing.selected_branch`
  - `routing.skill_route`
  - `routing.rationale`
  - `run_total_tokens` 유지
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - `report_agent`, `files_agent`, `export_agent`, `viz_agent`는 direct branch
  - `sqldb_agent`, `query_agent`, `in_house_model_agent`는 `semantic_extractor`로 먼저 감
- 비고
  - 현재 step이 없으면 예외가 발생한다.

### `report_agent`

- 구현: `nodes/report_agent.py`
- 읽는 state
  - 현재 planner step
  - `execution.context_summary`
  - `execution.review`
  - `execution.step_outputs`
  - `department_id`
  - `run_total_tokens`
- 입력 builder
  - `build_planner_step_input_messages()`
  - `build_branch_execution_context_messages()`
- 직접 쓰는 state
  - `messages`
  - `execution.latest_skill_output`
  - `execution.latest_step_index`
  - `execution.step_outputs[]`
  - `run_total_tokens`
- wrapper 추가 갱신
  - 이후 reviewer wrapper가 `execution.review`, `execution.context_summary`, `execution.step_outputs[].status`, `planner.current_step_index`를 갱신할 수 있다.
- 분기 기준
  - 다음 노드는 항상 `synthesize_reviewer`
- 비고
  - tool call이 나오면 `ToolMessage`를 붙여 2차 호출을 수행할 수 있다.
  - 이 노드는 `final_response`를 직접 만들지 않는다.

### `files_agent`

- 구현: `nodes/files_agent.py`
- 읽는 state
  - 현재 planner step
  - `execution.context_summary`
  - `execution.review`
  - `execution.step_outputs`
  - `run_total_tokens`
- 입력 builder
  - `build_planner_step_input_messages()`
  - `build_branch_execution_context_messages()`
- 직접 쓰는 state
  - `execution.latest_skill_output`
  - `execution.latest_step_index`
  - `execution.step_outputs[]`
  - `run_total_tokens`
- wrapper 추가 갱신
  - reviewer wrapper 후처리 동일
- 분기 기준
  - 다음 노드는 `synthesize_reviewer`

### `export_agent`

- 구현: `nodes/export_agent.py`
- 계약은 `files_agent`와 동일하며 route만 다르다.

### `viz_agent`

- 구현: `nodes/viz_agent.py`
- 읽는 state
  - 현재 planner step
  - `history_messages`
  - `sanitized_messages`
  - `execution.context_summary`
  - `execution.review`
  - `execution.step_outputs`
  - `run_total_tokens`
- 입력 builder
  - 텍스트 응답: `build_planner_step_input_messages()`, `build_branch_execution_context_messages()`
  - 차트 생성: `history_messages + build_current_turn_messages()`
- 직접 쓰는 state
  - `messages`
  - `execution.latest_skill_output`
  - `execution.latest_step_index`
  - `execution.step_outputs[].artifacts.chartjs`
  - `run_total_tokens`
- wrapper 추가 갱신
  - reviewer wrapper 후처리 동일
- 분기 기준
  - 다음 노드는 `synthesize_reviewer`
- 비고
  - chart generation 실패는 warning log만 남기고 텍스트 응답은 유지한다.
  - 차트가 있으면 reviewer LLM 검증을 생략하는 shortcut 대상이 될 수 있다.

### `semantic_extractor`

- 구현: `nodes/semantic_extractor_agent.py`
- 읽는 state
  - `history_messages`
  - `sanitized_messages`
  - 현재 planner step
  - `requirement_segments`
  - `routing.selected_branch`
  - `run_total_tokens`
- 입력 builder
  - `build_input_messages()`
  - `build_planner_step_context_messages()`
  - `build_requirement_segment_context_messages()`
- 직접 쓰는 state
  - `semantic_extraction`
  - `run_total_tokens`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - 다음 노드는 항상 `auth_check`
- 비고
  - selected branch가 gated branch가 아니면 기존 `semantic_extraction`을 그대로 통과시킨다.

### `auth_check`

- 구현: `nodes/auth_check.py`
- 읽는 state
  - `routing.selected_branch`
  - `semantic_extraction`
- 입력 builder
  - 없음
- 직접 쓰는 state
  - `auth_probe.branch`
  - `auth_probe.provider_type`
  - `auth_probe.checked_via_api`
  - `auth_probe.ready`
  - `auth_probe.summary`
  - `auth_probe.request_payload`
  - `routing.selected_branch`
  - `routing.skill_route`
  - `routing.auth_status`
  - deny 시 `routing.post_history_destination=access_deny`
  - deny 시 `messages`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - `routing.auth_status == "authorized"`면 gated branch 실행
  - 아니면 `history_saver`
- 비고
  - 현재 구현은 실제 API probe가 아니라 branch별 minimum payload scaffold 검증이다.
  - deny 시 `final_response`를 직접 세팅하지 않으므로, 이후 `history_saver`가 `messages` 또는 기존 상태를 기준으로 최종 응답을 resolve한다.

### `sqldb_agent`

- 구현: `nodes/sqldb_agent.py`
- 읽는 state
  - 현재 planner step
  - `semantic_extraction`
  - `auth_probe`
  - `execution.context_summary`
  - `execution.review`
  - `execution.step_outputs`
  - `run_total_tokens`
- 입력 builder
  - `build_planner_step_input_messages()`
  - `build_branch_execution_context_messages()`
- 직접 쓰는 state
  - `execution.latest_skill_output`
  - `execution.latest_step_index`
  - `execution.step_outputs[]`
  - `run_total_tokens`
- wrapper 추가 갱신
  - reviewer wrapper 후처리 동일
- 분기 기준
  - 다음 노드는 `synthesize_reviewer`

### `query_agent`

- 구현: `nodes/query_agent.py`
- 계약은 `sqldb_agent`와 동일하며 route만 다르다.

### `in_house_model_agent`

- 구현: `nodes/in_house_model_agent.py`
- 계약은 `sqldb_agent`와 동일하며 route만 다르다.

### `synthesize_reviewer`

- 구현: `nodes/synthesize_reviewer_agent.py`
- 읽는 state
  - `planner.plan`
  - `planner.current_step_index`
  - `execution.review`
  - `execution.step_outputs`
  - `execution.latest_skill_output`
  - `run_total_tokens`
- 입력 builder
  - 일반 review: `build_synthesis_review_context_messages()`
  - 마지막 step 최종 합성: `build_final_synthesis_context_messages()`
- 직접 쓰는 state
  - 항상 `execution.review` 임시값
  - 마지막 step 통과 시 `final_response`
  - `run_total_tokens`
- wrapper 추가 갱신
  - `execution.review`를 retry/pass/advance 기준으로 재확정
  - `execution.context_summary` 재구성
  - 통과한 현재 step의 `execution.step_outputs[].status=passed`
  - `planner.current_step_index` 증가 또는 유지
  - `execution.latest_step_index` 재정렬
- 분기 기준
  - `transition_reason`은 wrapper가 정하고, 실제 분기도 wrapper 이후 값으로 결정된다.
- 비고
  - chart artifact가 있는 `viz_agent` step은 reviewer LLM을 생략하고 pass 처리한다.
  - 마지막 step에서 현재 step이 viz면 그 텍스트를 final response로 유지한다.
  - 마지막 step이 viz가 아니어도 기존 viz anchor 텍스트가 있으면 최종 합성 결과 앞부분에 anchor를 유지한다.

### `fallback_agent`

- 구현: `nodes/fallback_agent.py`
- 읽는 state
  - 현재 planner step
  - `planner.current_step_index`
  - `execution.review`
  - `execution.latest_skill_output`
  - `execution.step_outputs`
  - `run_total_tokens`
- 입력 builder
  - `build_fallback_context_messages()`
- 직접 쓰는 state
  - `final_response`
  - `messages`
  - `run_total_tokens`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - 다음 노드는 `governance_pii_checker_agent`

### `governance_pii_checker_agent`

- 구현: `nodes/governance_pii_checker_agent.py`
- 읽는 state
  - `display_response`
  - `final_response`
  - `execution.latest_skill_output`
  - `messages`
  - 기존 `governance`
  - `run_total_tokens`
- 입력 builder
  - `build_governance_context_messages()`
- 직접 쓰는 state
  - `governance.passed`
  - `governance.feedback`
  - pass면 `messages`, `final_response`, `display_response`
  - fail이면 `messages`, `final_response`, `display_response`
  - `run_total_tokens`
- wrapper 추가 갱신
  - `governance.*` 재확정
  - `routing.post_history_destination=governance_pass|governance_fail`
- 분기 기준
  - 다음 노드는 항상 `history_saver`

### `history_saver`

- 구현: `nodes/history_saver.py`
- 읽는 state
  - `display_response`
  - `final_response`
  - `execution.latest_skill_output`
  - `messages`
  - `sanitized_messages`
  - `skip_history_save`
  - `thread_id`
  - `run_total_tokens`
- 입력 builder
  - 최종 응답 resolve: `get_final_response_text()`
  - suggested questions tool 입력은 `final_response` 기반
- 직접 쓰는 state
  - `final_response`
  - `suggested_questions`
  - `run_total_tokens`
- wrapper 추가 갱신
  - 없음
- 분기 기준
  - 다음은 `END`
- 비고
  - `skip_history_save=true`면 DB 저장만 생략하고 state 확정은 계속 한다.
  - DB에는 `sanitized_messages[0]`와 resolve된 `final_response`를 저장한다.

## Wrapper가 확정하는 상태

실제 그래프 분기는 몇몇 node의 “직접 반환값”이 아니라 wrapper 후처리 결과에 의해 결정된다.

### Preflight wrapper

- 위치: `graph.py::_preflight_guardrail_wrapper_node`
- 입력
  - `preflight_guardrail` 결과
- 추가로 쓰는 state
  - interrupt일 때 `routing.post_history_destination=guardrail_block`
- 목적
  - 이후 `history_saver`에서 종료 성격을 구분할 수 있게 함

### Reviewer wrapper

- 위치: `graph.py::_synthesize_reviewer_wrapper_node`
- 입력
  - `synthesize_reviewer`의 임시 `execution.review`
  - 기존 `execution.review`
  - 현재 `planner.plan`과 `planner.current_step_index`
  - 현재 `execution.step_outputs`
- 추가로 확정하는 state
  - `execution.review.retry_count`
  - `execution.review.retry_step_index`
  - `execution.review.escalation_reason`
  - `execution.review.transition_reason`
  - pass 시 현재 step의 `execution.step_outputs[].status=passed`
  - `execution.context_summary`
  - `planner.current_step_index`
  - `execution.latest_step_index`
- 목적
  - 실제 retry loop와 next step advance를 한 곳에서 확정

### Governance wrapper

- 위치: `graph.py::_governance_wrapper_node`
- 입력
  - `governance_pii_checker_agent` 결과
- 추가로 쓰는 state
  - `governance.*` 재확정
  - `routing.post_history_destination=governance_pass|governance_fail`

## 상태가 쌓이는 방식

아래는 문서 기준으로 가장 중요한 상태 누적 시나리오다.

### 1. 일반 분석 성공 경로

1. `history_loader`
   - 기존 대화가 있으면 `history_messages`를 적재한다.
2. `preflight_guardrail`
   - 현재 턴 human 입력을 `sanitized_messages`에 적재한다.
3. `requirements_segmenter_agent`
   - `requirement_segments`를 만든다.
4. `planner_agent`
   - `planner.*`를 확정하고 `execution.review`를 초기화한다.
5. `skill_router`
   - 현재 step의 `routing.selected_branch`를 정한다.
6. 실행 branch
   - branch 결과를 `execution.latest_skill_output`과 `execution.step_outputs[]`에 draft 상태로 누적한다.
   - `viz_agent`면 `execution.step_outputs[].artifacts.chartjs`를 채운다.
7. `synthesize_reviewer`
   - 현재 step 초안을 review한다.
8. reviewer wrapper
   - 통과면 현재 step output의 `status=passed`
   - `execution.context_summary` 갱신
   - 다음 step이 있으면 `planner.current_step_index += 1`
   - 마지막 step이면 `transition_reason=plan_completed`
9. 마지막 step 완료 시
   - `synthesize_reviewer`가 `final_response`를 만든다.
10. `governance_pii_checker_agent`
   - `messages`, `final_response`, `display_response`, `governance`를 최종 확정한다.
11. `history_saver`
   - `get_final_response_text()` 우선순위로 최종 텍스트를 다시 resolve한다.
   - `suggested_questions`를 만들고 history에 저장한다.

### 2. Planner follow-up 경로

1. `planner_agent`
   - `planner.sufficient_info=false`
   - `planner.followup_message` 생성
   - `routing.post_history_destination=planner_followup`
   - `final_response`와 `messages`를 즉시 세팅
2. `history_saver`
   - 위 follow-up 응답을 저장하고 `suggested_questions`를 붙인다.

### 3. Guardrail interrupt 경로

1. `preflight_guardrail`
   - `sanitized_messages`에는 redacted current-turn message 저장
   - `guardrail_action=interrupt`
   - `messages`, `final_response`, `display_response`에 차단 메시지 저장
2. preflight wrapper
   - `routing.post_history_destination=guardrail_block`
3. `history_saver`
   - 차단 메시지를 최종 응답으로 resolve하고 저장한다.

### 4. Auth deny 경로

1. `semantic_extractor`
   - gated branch용 `semantic_extraction` 생성
2. `auth_check`
   - `auth_probe.*` 생성
   - `routing.auth_status=denied`
   - `routing.post_history_destination=access_deny`
   - deny 안내 `messages` 추가
3. `history_saver`
   - `display_response`나 `final_response`가 없으면 `messages` 또는 `execution.latest_skill_output` 기준으로 최종 응답을 resolve한다.

### 5. Reviewer retry / fallback 경로

1. 실행 branch가 `execution.step_outputs[]`에 draft output 기록
2. `synthesize_reviewer`
   - `execution.review.passed=false` 임시값 반환
3. reviewer wrapper
   - 같은 step 기준 `retry_count += 1`
   - 아직 한도 미만이면 `transition_reason=retry_same_step`
   - 한도 초과면 `transition_reason=review_retry_exhausted`
   - `escalation_reason` 기록
4. `fallback_agent`
   - 막힌 step, feedback, 누적 outputs를 바탕으로 사용자용 설명을 `final_response`와 `messages`에 쓴다.
5. `governance_pii_checker_agent`와 `history_saver`
   - 최종 표현을 정리하고 저장한다.

## 문서 사용 시 주의할 점

- 실행 branch 대부분은 `final_response`를 직접 쓰지 않는다. 실제 누적의 중심은 `execution.latest_skill_output`과 `execution.step_outputs[]`다.
- `synthesize_reviewer`가 직접 쓰는 `execution.review`는 최종 값이 아니다. retry/pass/advance는 wrapper가 확정한다.
- `history_saver`는 단순 저장기보다 “최종 응답 resolve + suggested questions 생성 + 저장” 역할을 같이 한다.
- chart artifact는 top-level이 아니라 해당 step의 `execution.step_outputs[].artifacts.chartjs`에만 보관된다.
