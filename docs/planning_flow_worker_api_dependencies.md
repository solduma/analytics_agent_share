# Planning Flow (Worker/API Dependency Map)

## 1) 목적

이 문서는 현재 코드 기준으로 planning(HITL 포함) 흐름을 `UI ↔ API ↔ Worker` 관점에서 정리한다.

- 대상 코드
  - `packages/core/src/analytics_agent_core/state.py`
  - `packages/api/src/analytics_agent_api/main.py`
  - `packages/worker/src/analytics_agent_worker/agent/graph.py`
  - `packages/worker/src/analytics_agent_worker/agent/worker.py`
  - `packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py`
  - `packages/worker/src/analytics_agent_worker/agent/nodes/plan_approval_gate.py`
  - `packages/ui/src/analytics_agent_ui/app.py`

## 2) 핵심 계약 (Core State Contract)

planning/HITL의 공통 계약은 `analytics_agent_core.state`에 정의되어 API와 Worker가 함께 사용한다.

- 요청 모델
  - `ChatRequest`
  - 필드: `user_id`, `thread_id`, `department_id`, `messages`, `hitl`
  - `hitl`은 resume 전용 페이로드 (`decision`, `request_id`, `edit_instruction`)

- 그래프 상태
  - `GraphState.planner`
  - `GraphState.routing`
  - `GraphState.execution`
  - `GraphState.hitl`
  - `GraphState.allow_hitl`
  - `GraphState.final_response`
  - `GraphState.run_total_tokens`

- planning 관련 라우팅 상태값
  - `routing.post_history_destination` 후보에 `planner_followup`, `hitl_rejected`, `hitl_edit_requested` 등이 포함됨

## 3) 엔드투엔드 요청 경로

### 3.1 첫 요청 (일반 메시지)

1. UI(`app.py`)가 사용자 메시지를 `POST /chat/stream`으로 전달한다.
2. API(`main.py`)는 `req.hitl is None`이면 `LLMService.astream(...)`을 호출한다.
3. Worker(`worker.py`)는 그래프 입력 상태를 만들고 LangGraph 이벤트 스트림을 소비한다.
4. API는 Worker가 내보낸 sentinel/chunk를 SSE로 변환한다.
5. UI는 SSE를 받아 토큰, 노드 진행상태, 차트, HITL 이벤트를 렌더링한다.

### 3.2 HITL 재개 요청 (approve/edit/reject)

1. UI가 HITL 액션 또는 수정 입력으로 `POST /chat/stream`을 다시 호출한다.
2. 이때 payload의 `hitl` 필드에 `decision`, `request_id`, `edit_instruction`이 들어간다.
3. API는 `req.hitl is not None`이면 `LLMService.astream_resume(...)`을 호출한다.
4. Worker는 `Command(resume=...)`로 동일 thread/run 컨텍스트를 재개한다.

## 4) Worker 그래프에서 planning 분기

그래프 정의: `packages/worker/src/analytics_agent_worker/agent/graph.py`

고정 주요 흐름:

`START -> history_loader -> preflight_guardrail -> requirements_segmenter_agent -> planner_agent`

planner 이후 분기:

- `planner.sufficient_info == false`이면 `history_saver`로 종료
- `planner.sufficient_info == true`이면 `plan_approval_gate`로 이동

approval gate 이후 분기:

- `hitl.status == approved` -> `skill_router`
- `hitl.status == edit_requested` -> `planner_agent`로 회귀(re-plan)
- 그 외(rejected 포함) -> `history_saver`

분석 실행 구간:

- `skill_router`가 branch 선택
- 일부 branch(`sqldb_agent`, `query_agent`, `in_house_model_agent`)는 `semantic_extractor -> auth_check`를 거친 뒤 실행
- 모든 skill 출력은 `synthesize_reviewer`로 합류
- reviewer 결과에 따라 `skill_router` 재시도 루프 또는 `fallback_agent` 또는 `governance_pii_checker_agent`
- 최종적으로 항상 `history_saver -> END`

## 5) Planner 노드 상세

파일: `packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py`

planner가 수행하는 일:

- `requirement_segments`, `history_messages`, `hitl edit_instruction`를 포함해 planner 입력 메시지 생성
- structured output을 `NormalizedPlannerDecision`으로 정규화
- `sufficient_info=false` 또는 plan empty면 follow-up 메시지 생성
- 결과를 `planner` 상태 블록으로 기록
  - `analysis_plan`
  - `plan`
  - `sufficient_info`
  - `data_readiness`
  - `followup_message`
  - `current_step_index=0`

주의 포인트:

- HITL 수정 요청(`edit_requested`)이 있으면 planner 입력에 `edit_instruction`을 포함해 재계획한다.
- 로그는 `node_start` / `node_end` / `error` 패턴으로 남긴다.

## 6) Plan Approval Gate 상세 (HITL)

파일: `packages/worker/src/analytics_agent_worker/agent/nodes/plan_approval_gate.py`

동작:

- planner 결과가 실행 불가(`sufficient_info=false` 또는 plan empty)면 gate를 skip 처리
- `allow_hitl=false`면 자동 승인(`approved`) 처리
- `allow_hitl=true`면 `interrupt(...)`로 사용자 결정을 기다림

결정별 상태 변경:

- `approve`
  - `hitl.status=approved`
  - 다음 라우팅은 `skill_router`
- `edit`
  - `hitl.status=edit_requested`
  - planner 상태를 재수립 가능한 값으로 초기화(`plan=[]`, `sufficient_info=false`)
  - 다음 라우팅은 `planner_agent`
- `reject`
  - `hitl.status=rejected`
  - `routing.post_history_destination=hitl_rejected`
  - `final_response` 즉시 설정 후 `history_saver`로 종료

## 7) API가 Worker 스트림을 SSE로 변환하는 방식

파일: `packages/api/src/analytics_agent_api/main.py` (`/chat/stream`)

API는 Worker에서 받은 타입별 chunk를 아래 SSE payload로 매핑한다.

- `NodeLifecycleEvent` -> `{"type":"node", ...}`
- `ChartJSArtifact` -> `{"type":"chartjs", ...}`
- `DashboardFilterArtifact` -> `{"type":"dashboard_filter", ...}`
- `SuggestedQuestionsArtifact` -> `{"type":"suggested_questions", ...}`
- `HitlArtifact` -> `{"type":"hitl", "stage", "request_id", "question", "plan_preview", "allowed_decisions"}`
- 텍스트 청크 -> `{"token":"..."}`
- 종료 -> `{"done":true}`

## 8) Worker 스트리밍 구현에서 planning/HITL가 드러나는 지점

파일: `packages/worker/src/analytics_agent_worker/agent/worker.py`

핵심 동작:

- `LLMService`는 서비스 인스턴스 단위 `InMemorySaver` checkpointer를 유지한다.
- `astream(...)`은 일반 실행 경로이며 내부적으로 `allow_hitl=true`로 그래프를 실행한다.
- `_astream_v2_events(...)`는 LangGraph 이벤트를 순회하면서
  - 노드 진행 이벤트를 `NodeLifecycleEvent`로 변환
  - `viz_agent` custom artifact를 버퍼링
  - `history_saver` 종료 시 artifact를 먼저 flush한 뒤 최종 텍스트를 내보냄
- `history_saver` 없이 끝난 경우(interrupt) `app.get_state(...)` snapshot에서 HITL payload를 추출해 `HitlArtifact`를 내보낸다.

resume 경로:

- `astream_resume(...)`은 `Command(resume=...)`를 사용한다.
- API가 전달한 `decision/request_id/edit_instruction`이 그대로 LangGraph 재개 입력이 된다.

## 9) UI가 HITL를 처리하는 방식

파일: `packages/ui/src/analytics_agent_ui/app.py`

- SSE에서 `type=hitl` 이벤트 수신 시 `_show_hitl_prompt(...)`로 승인/중단 버튼을 띄운다.
- 수정 요청은 일반 입력창에 텍스트를 치면 `decision=edit`로 자동 릴레이된다.
- 모든 HITL 결론은 `_relay_hitl_decision(...)`에서 다시 `/chat/stream`으로 전송된다.

보조 스크립트:

- `packages/ui/src/analytics_agent_ui/public/hitl_controls.js`
- 채팅 하단에 승인/수정요청/중단 도킹 UI를 구성하고, 수정요청 텍스트를 전송 포맷으로 주입한다.

## 10) API-Worker 의존성 정리

`packages/api/src/analytics_agent_api/main.py`는 Worker 계층에 직접 의존한다.

- `LLMService`를 직접 import해서 `/chat`, `/chat/stream`을 수행한다.
- Worker sentinel 타입(`ChartJSArtifact`, `HitlArtifact` 등)을 import해서 SSE로 변환한다.
- `run_agent_task`를 import해 `/chart/action`에서 Celery 재분석 경로를 호출한다.

즉 현재 구조는 "API가 Worker를 오케스트레이션 + 타입 매핑"하는 형태이며, planning/HITL의 실질 실행 주체는 Worker 그래프다.

## 11) `/chat/stream`과 `/chart/action`의 의존성 차이

- `/chat/stream`
  - 실시간 LangGraph 실행
  - planning/HITL 포함
  - `LLMService.astream` / `astream_resume` 사용

- `/chart/action`
  - 차트 편집/추가/필터 전용
  - planning/HITL 직접 경로 아님
  - 필요 시 `run_agent_task.delay(...)`로 Celery 재분석을 트리거

## 12) 간단 시퀀스 다이어그램

```mermaid
sequenceDiagram
    participant UI as Chainlit UI
    participant API as FastAPI /chat/stream
    participant W as Worker LLMService
    participant G as LangGraph

    UI->>API: POST /chat/stream (messages)
    API->>W: astream(...)
    W->>G: run graph (allow_hitl=true)
    G-->>W: interrupt(plan_approval) or final state events
    W-->>API: HitlArtifact or token/node/chart artifacts
    API-->>UI: SSE(type=hitl / token / node / chartjs / done)

    UI->>API: POST /chat/stream (hitl decision)
    API->>W: astream_resume(decision, request_id, edit_instruction)
    W->>G: Command(resume=...)
    G-->>W: resumed events + final response
    W-->>API: artifacts + tokens
    API-->>UI: SSE tokens + done
```

