# 분석 그래프 상태 흐름 따라읽기

## 이 문서는 무엇을 쉽게 설명하나

이 문서는 실제 메인 그래프가 어떤 순서로 움직이고, 그때 `GraphState`의 어떤 키를 읽고 쓰는지를
"한 단계씩 따라가며" 이해할 수 있게 정리한 가이드다.

- source-of-truth
  - `packages/worker/src/analytics_agent_worker/agent/graph.py`
  - `packages/worker/src/analytics_agent_worker/tools/node_utils.py`
  - `packages/worker/src/analytics_agent_worker/agent/nodes/*.py`
  - `packages/core/src/analytics_agent_core/state.py`
- 이 문서의 목표
  - `history_loader -> preflight_guardrail -> requirements_segmenter_agent -> planner_agent -> skill_router`
  - `중간 agent 공통 계약`
  - `synthesize_reviewer -> 다시 skill_router로 가는 루프`
  - `governance_pii_checker_agent`
- 일부러 자세히 다루지 않는 범위
  - `report_agent`
  - `viz_agent`
  - `sqldb_agent`
  - `query_agent`
  - `in_house_model_agent`
  - `semantic_extractor`
  - `auth_check`
  - `fallback_agent`
  - `history_saver`

즉, 이 문서는 "중간 agent 각각이 뭘 하느냐"보다 "그래프가 상태를 어떻게 들고 다음 단계로 넘기느냐"에 집중한다.

## 먼저 잡고 가야 하는 핵심 state

이번 가이드에서 계속 보게 되는 key만 먼저 추려 보면 아래와 같다.

| state key | 누가 주로 읽나 | 언제 채워지나 | 예시 값 |
|---|---|---|---|
| `messages` | preflight, governance, history_saver | LangGraph 런타임 동안 계속 누적 | `[HumanMessage(...), AIMessage(...)]` |
| `history_messages` | requirements, planner, 일부 helper | `history_loader` | 이전 턴 대화 목록 |
| `sanitized_messages` | requirements, planner, 이후 LLM 입력의 출발점 | `preflight_guardrail` | 현재 턴 user message 1개 |
| `requirement_segments` | planner, helper | `requirements_segmenter_agent` | 요청을 쪼갠 segment 배열 |
| `planner` | skill_router, reviewer, helper | `planner_agent` | `plan`, `sufficient_info`, `current_step_index` 등 |
| `routing` | graph 분기 함수, auth, history_saver | skill_router / wrapper | `selected_branch`, `post_history_destination` 등 |
| `execution` | 중간 agent, reviewer, governance helper | 중간 agent + reviewer wrapper | `latest_skill_output`, `step_outputs`, `review` |
| `final_response` | governance, history_saver | reviewer 또는 governance | 최종 응답 후보 텍스트 |
| `display_response` | governance, history_saver | governance 또는 차단 경로 | 사용자에게 실제 보여줄 텍스트 |
| `governance` | governance wrapper, history_saver | `governance_pii_checker_agent` | `{passed, feedback}` |

### `planner` 안에서 자주 보는 값

```json
{
  "analysis_plan": "{\"sufficient_info\": true, ...}",
  "plan": [
    {
      "route": "report_agent",
      "source_segment_indexes": [1],
      "exclusion_filters": [],
      "rationale": "요약이 목적이므로 report_agent가 적합하다.",
      "objective": "지난달 실적을 요약한다.",
      "required_data": ["sales summary"],
      "expected_output": "실적 요약 문단"
    }
  ],
  "sufficient_info": true,
  "data_readiness": "ready",
  "followup_message": "",
  "current_step_index": 0
}
```

### `execution` 안에서 자주 보는 값

```json
{
  "context_summary": "Latest analysis output: ...",
  "latest_skill_output": "지난달 실적은 ...",
  "latest_step_index": 0,
  "step_outputs": [
    {
      "step_index": 0,
      "route": "report_agent",
      "objective": "지난달 실적을 요약한다.",
      "expected_output": "실적 요약 문단",
      "text_output": "지난달 실적은 ...",
      "chartjs_artifacts": [],
      "status": "draft"
    }
  ],
  "review": {
    "feedback": "",
    "passed": false,
    "retry_count": 0,
    "retry_step_index": 0,
    "escalation_reason": "",
    "transition_reason": ""
  }
}
```

## 한눈에 보는 축약 흐름

아래 그림은 이번 문서에서 따라갈 부분만 남긴 축약 버전이다.

```mermaid
flowchart TD
    A[START] --> B[history_loader]
    B --> C[preflight_guardrail]
    C -->|interrupt| Z[history_saver로 종료]
    C -->|proceed| D[requirements_segmenter_agent]
    D --> E[planner_agent]
    E -->|sufficient_info=false| Z
    E -->|sufficient_info=true| F[skill_router]
    F --> G[중간 agent 공통 박스]
    G --> H[synthesize_reviewer]
    H -->|retry_same_step| F
    H -->|advance_to_next_step| F
    H -->|plan_completed| I[governance_pii_checker_agent]
    I --> Z
```

중요한 포인트는 두 가지다.

1. `skill_router`는 "지금 몇 번째 step을 실행해야 하는지"를 `planner.current_step_index`로 판단한다.
2. `synthesize_reviewer`는 단순 검토만 하지 않고, wrapper에서 다음 분기 이유를 확정해서 다시 `skill_router`로 보낼지, `governance`로 보낼지를 결정한다.

## 1. `history_loader`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/history_loader.py`

### 이 단계의 역할

현재 턴을 건드리지 않고, 이전 턴 대화만 `history_messages`에 따로 불러온다.

### 무엇을 읽나

- `messages`
- `thread_id`

### 어떤 `input_messages`를 만드나

- 없음
- LLM 호출이 없는 노드다

### 무엇을 적재하나

- `history_messages`

### 왜 `messages`에 바로 합치지 않나

현재 턴의 최신 user message는 아직 "이번 실행 중인 입력"이다.
그래서 이 노드는 과거 대화만 `history_messages`에 담고,
이후 helper가 필요할 때만 `history_messages + sanitized_messages`를 합쳐 쓴다.

### 예시

현재 런타임 state가 아래처럼 들어왔다고 하자.

```json
{
  "thread_id": "thread-123",
  "messages": [
    {"type": "human", "content": "지난달 실적 요약해줘"}
  ]
}
```

그러면 `history_loader` 이후에는 대략 이런 상태가 추가된다.

```json
{
  "history_messages": [
    {"type": "human", "content": "지난주 실적 보여줘"},
    {"type": "ai", "content": "지난주 실적은 ..."}
  ]
}
```

### 이 단계가 끝나면 꼭 기억할 것

이 단계는 "과거 대화 적재"만 한다.  
현재 턴은 여전히 `messages`에 있고, 이후 노드들은 `history_messages`를 참조용으로만 사용한다.

## 2. `preflight_guardrail`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/preflight_guardrail.py`
- wrapper 위치: `packages/worker/src/analytics_agent_worker/agent/graph.py`

### 이 단계의 역할

현재 턴의 마지막 human message 하나를 검사해서,
이후 그래프가 안전하게 사용할 현재 턴 입력을 `sanitized_messages`로 만든다.

### 무엇을 읽나

- `messages`

### 어떤 `input_messages`를 만드나

- 없음
- 정규식 기반 검사만 수행한다

### 무엇을 적재하나

항상:
- `sanitized_messages`
- `guardrail_action`

차단(`interrupt`)이면 추가로:
- `messages`
- `final_response`
- `display_response`

wrapper가 추가로:
- `routing.post_history_destination = "guardrail_block"`

### 정상 진행 예시

입력:

```json
{
  "messages": [
    {"type": "human", "content": "지난달 실적 요약해줘"}
  ]
}
```

출력 핵심:

```json
{
  "sanitized_messages": [
    {"type": "human", "content": "지난달 실적 요약해줘"}
  ],
  "guardrail_action": "proceed"
}
```

### 차단 예시

입력:

```json
{
  "messages": [
    {"type": "human", "content": "010-1234-5678 고객 문의 내역 요약해줘"}
  ]
}
```

출력 핵심:

```json
{
  "sanitized_messages": [
    {"type": "human", "content": "개인정보 포함된 문의"}
  ],
  "guardrail_action": "interrupt",
  "final_response": "개인정보가 포함된 요청은 처리할 수 없습니다....",
  "display_response": "개인정보가 포함된 요청은 처리할 수 없습니다....",
  "messages": [
    {"type": "ai", "content": "개인정보가 포함된 요청은 처리할 수 없습니다...."}
  ]
}
```

### 다음 분기

- `guardrail_action == "interrupt"`면 planner까지 가지 않고 종료 경로로 빠진다
- 아니면 `requirements_segmenter_agent`로 간다

### 이 단계가 끝나면 꼭 기억할 것

이후 LLM 입력의 기준은 `messages`가 아니라 `sanitized_messages`다.  
즉, 현재 턴 원문을 그대로 쓰는 것이 아니라 preflight를 통과한 버전을 기준으로 다음 노드가 움직인다.

## 3. `requirements_segmenter_agent`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/requirements_segmenter_agent.py`

### 이 단계의 역할

현재 요청을 planner가 step으로 쪼개기 쉽게 `requirement_segments` 배열로 정리한다.

### 무엇을 읽나

- `sanitized_messages`
- `history_messages`
- `run_total_tokens`

### 어떤 `input_messages`를 만드나

실제 형태는 `SystemMessage + HumanMessage` 두 개다.

```python
SystemMessage(content=node_system_prompt)
HumanMessage(content="""
Current request:
"지난달 실적 요약해줘"

Reference conversation:
- [1] user: 지난주 실적 보여줘
- [2] assistant: 지난주 실적은 ...
""")
```

### 왜 segment를 먼저 만드나

planner는 "이 요청을 몇 step으로 나눌지"를 정해야 한다.
그 전에 요청을 실행 단위로 정리해두면,
어떤 segment가 history를 참조하는지, 어떤 segment가 negative 조건을 가지는지를 planner가 그대로 가져다 쓸 수 있다.

### 무엇을 적재하나

- `requirement_segments`
- `run_total_tokens`

### 예시

```json
{
  "requirement_segments": [
    {
      "text": "지난달 실적을 요약해줘",
      "negatives": [],
      "resolved_from_history": false,
      "reference_target": "none",
      "reference_summary": "",
      "reference_message_indexes": []
    }
  ]
}
```

history를 참조하는 요청이면 이렇게 될 수도 있다.

```json
{
  "requirement_segments": [
    {
      "text": "방금 설명한 내용을 표로 다시 정리해줘",
      "negatives": ["장문 설명 제외"],
      "resolved_from_history": true,
      "reference_target": "assistant_response",
      "reference_summary": "직전 assistant 답변을 표 형식으로 다시 정리",
      "reference_message_indexes": [3]
    }
  ]
}
```

### 이 단계가 끝나면 꼭 기억할 것

planner는 user request 원문보다 `requirement_segments`를 더 직접적으로 본다.  
특히 `reference_target`, `reference_summary`, `reference_message_indexes`는 "이 요청이 과거 대화를 어떻게 다시 쓰는가"를 설명하는 중요한 힌트다.

## 4. `planner_agent`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py`

### 이 단계의 역할

`requirement_segments`를 읽고,
"지금 바로 실행 가능한가?"와 "가능하다면 몇 개 step으로 어떤 route를 탈 것인가?"를 `planner` state로 정리한다.

### 무엇을 읽나

- `requirement_segments`
- `history_messages`
- `sanitized_messages`
- 기존 `execution.review` 초기값 참조

### 어떤 `input_messages`를 만드나

실제 구조는 `SystemMessage + HumanMessage`다.
`HumanMessage` 안에는 segment 정보와 필요한 경우 참조 history가 문자열로 들어간다.

```python
SystemMessage(content=planner_system_prompt)
HumanMessage(content="""
Segmented requirements:
1. text=지난달 실적을 요약해줘 | negatives=- | resolved_from_history=false | reference_target=none | ...

Reference conversation:
- user: 지난주 실적 보여줘
- assistant: 지난주 실적은 ...
""")
```

### 무엇을 적재하나

항상:
- `planner.analysis_plan`
- `planner.plan`
- `planner.sufficient_info`
- `planner.data_readiness`
- `planner.followup_message`
- `planner.current_step_index = 0`
- `execution.review` 초기화

정보가 부족하면 추가로:
- `routing.post_history_destination = "planner_followup"`
- `final_response`
- `messages += [AIMessage(followup_message)]`

### planner 결과 예시

```json
{
  "planner": {
    "analysis_plan": "{\"sufficient_info\": true, \"plan\": [...]}",
    "plan": [
      {
        "route": "report_agent",
        "source_segment_indexes": [1],
        "exclusion_filters": [],
        "rationale": "요약 문서 형태 응답이 적합하다.",
        "objective": "지난달 실적 핵심 지표를 요약한다.",
        "required_data": ["sales summary"],
        "expected_output": "핵심 지표 요약 문단"
      },
      {
        "route": "viz_agent",
        "source_segment_indexes": [1],
        "exclusion_filters": [],
        "rationale": "요약 뒤에 차트로 추세를 보여주는 것이 유용하다.",
        "objective": "월간 추세 차트를 만든다.",
        "required_data": ["monthly trend"],
        "expected_output": "Chart.js artifact와 짧은 설명"
      }
    ],
    "sufficient_info": true,
    "data_readiness": "ready",
    "followup_message": "",
    "current_step_index": 0
  }
}
```

### `sufficient_info=false` 예시

```json
{
  "planner": {
    "plan": [],
    "sufficient_info": false,
    "followup_message": "기간 조건이 없어 바로 분석을 진행하기 어렵습니다. 조회 기간을 알려주세요.",
    "current_step_index": 0
  },
  "routing": {
    "post_history_destination": "planner_followup"
  },
  "final_response": "기간 조건이 없어 바로 분석을 진행하기 어렵습니다. 조회 기간을 알려주세요."
}
```

### 다음 분기

- `planner.sufficient_info == false`면 종료 경로
- `true`면 `skill_router`

### 이 단계가 끝나면 꼭 기억할 것

실행 순서를 정하는 기준은 `planner.plan[]`이고,  
지금 어느 step을 실행할지는 `planner.current_step_index` 하나로 표현된다.

## 5. `skill_router`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/skill_router.py`

### 이 단계의 역할

현재 `planner.current_step_index`가 가리키는 step 하나를 꺼내서
실행에 필요한 라우팅 정보를 `routing`에 노출한다.

### 무엇을 읽나

- `planner.plan`
- `planner.current_step_index`

### 어떤 `input_messages`를 만드나

- 없음
- LLM 호출이 없는 노드다

### 무엇을 적재하나

- `routing.selected_branch`
- `routing.skill_route`
- `routing.rationale`

### 예시

현재 planner가 아래 상태라면:

```json
{
  "planner": {
    "current_step_index": 1,
    "plan": [
      {"route": "report_agent", "rationale": "요약 먼저"},
      {"route": "sqldb_agent", "rationale": "SQL 조회 필요"}
    ]
  }
}
```

`skill_router` 이후에는:

```json
{
  "routing": {
    "selected_branch": "sqldb_agent",
    "skill_route": "sql_agent",
    "rationale": "SQL 조회 필요",
    "auth_status": "",
    "post_history_destination": ""
  }
}
```

### `skill_route` alias 변환

| planner step의 `route` | `routing.skill_route` |
|---|---|
| `sqldb_agent` | `sql_agent` |
| `query_agent` | `query_agent` |
| `in_house_model_agent` | `in_house_model_agent` |
| 그 외 | `""` |

### 다음 분기

축약해서 보면:

- `report_agent`, `files_agent`, `export_agent`, `viz_agent`는 바로 중간 agent로 감
- `sqldb_agent`, `query_agent`, `in_house_model_agent`는 실제로는 `semantic_extractor -> auth_check -> 해당 agent`를 거침

이 문서에서는 이 전체를 "중간 agent 공통 박스"로 묶어 본다.

### 이 단계가 끝나면 꼭 기억할 것

`skill_router`는 실제 일을 하지 않는다.  
지금 step이 누구 차례인지만 `routing`에 적어두는 준비 단계다.

## 6. 중간 agent 공통 계약

관련 파일:
- 각 실행 노드: `packages/worker/src/analytics_agent_worker/agent/nodes/*.py`
- 공통 helper: `packages/worker/src/analytics_agent_worker/tools/node_utils.py`

이 문서에서는 각 agent 세부 로직은 생략하고,
"공통적으로 상태를 어떻게 읽고 적재하는가"만 본다.

### 보통 무엇을 읽나

- `planner.current_step_index`
- 현재 planner step
- `routing.selected_branch`
- `execution.context_summary`
- `execution.review.feedback`
- 누적 `execution.step_outputs`
- 필요한 경우 `semantic_extraction`, `auth_probe`, `sql_reference_context`

### 보통 어떤 `input_messages`를 만드나

가장 자주 나오는 패턴은 아래 둘의 결합이다.

```python
build_planner_step_input_messages(state, system_prompt)
build_branch_execution_context_messages(state)
```

즉 메시지 모양은 보통 이런 느낌이다.

```python
SystemMessage(content="report_agent system prompt ...")
HumanMessage(content="""
Current planner step:
objective=지난달 실적 핵심 지표를 요약한다.
expected_output=핵심 지표 요약 문단
required_data=sales summary
route=report_agent
source_segment_indexes=1
exclusion_filters=-
""")
HumanMessage(content="""
Execution context summary:
...

Previous reviewer feedback:
...

Accumulated step outputs:
...
""")
```

### 보통 무엇을 적재하나

대체로 아래 패턴을 따른다.

```json
{
  "messages": [
    {"type": "ai", "content": "...현재 step 결과..."}
  ],
  "execution": {
    "latest_skill_output": "...현재 step 결과...",
    "latest_step_index": 0,
    "step_outputs": [
      {
        "step_index": 0,
        "route": "report_agent",
        "objective": "...",
        "expected_output": "...",
        "text_output": "...",
        "chartjs_artifacts": [],
        "status": "draft"
      }
    ]
  }
}
```

### 예외: `viz_agent`

`viz_agent`는 `text_output` 외에 `chartjs_artifacts`를 함께 적재할 수 있다.

```json
{
  "step_index": 1,
  "route": "viz_agent",
  "text_output": "아래 차트는 월간 추세를 보여줍니다.",
  "chartjs_artifacts": [
    {"type": "chartjs", "config": {"type": "bar", "...": "..."}}
  ],
  "status": "draft"
}
```

### 이 단계가 끝나면 꼭 기억할 것

중간 agent는 보통 "현재 step의 초안"을 만든다.  
아직 `status`는 `draft`이고, 이 초안을 통과시킬지 다시 돌릴지는 `synthesize_reviewer`가 판단한다.

## 7. `synthesize_reviewer`

파일:
- node 본체: `packages/worker/src/analytics_agent_worker/agent/nodes/synthesize_reviewer_agent.py`
- wrapper: `packages/worker/src/analytics_agent_worker/agent/graph.py`

이 단계는 반드시 두 층으로 나눠서 보는 것이 이해가 쉽다.

## 7-1. node 본체가 하는 일

### 무엇을 읽나

- `planner.plan`
- `planner.current_step_index`
- 현재 step의 `execution.step_outputs[현재 step]`
- 기존 `execution.review`
- 마지막 step 여부

### 어떤 `input_messages`를 만드나

review용:

```python
SystemMessage(content=review_system_prompt)
HumanMessage(content="""
Current planner step:
objective=...
expected_output=...
route=...

Current review retry count:
1

Previous reviewer feedback:
근거가 부족합니다.

Current step output:
status=draft
text_output=...
chart_count=0

Previous step outputs summary:
...
""")
```

마지막 step 통과 후 최종 합성용:

```python
SystemMessage(content=final_synthesis_system_prompt)
HumanMessage(content="""
Planner analysis goal:
...

Accumulated step outputs:
...

Current terminal step output:
route=report_agent
text_output=...
chart_count=0
""")
```

### 무엇을 적재하나

우선 node 본체는 임시 review 결과를 만든다.

```json
{
  "execution": {
    "review": {
      "passed": true,
      "feedback": "현재 step 결과는 충분합니다.",
      "retry_count": 1,
      "retry_step_index": 0,
      "escalation_reason": "",
      "transition_reason": ""
    }
  }
}
```

마지막 step까지 통과하면 추가로:

```json
{
  "final_response": "최종 사용자 응답 초안"
}
```

### 특이사항

- 현재 step이 `viz_agent`이고 chart artifact가 있으면 reviewer LLM 검토를 생략하고 바로 통과 처리할 수 있다
- 하지만 이때도 최종 분기 확정은 wrapper가 한다

## 7-2. wrapper가 하는 일

wrapper는 node가 만든 임시 review 값을 받아서
"그래서 다음에 어디로 갈지"를 확정한다.

### wrapper가 추가로 확정하는 값

- `execution.review.transition_reason`
- `execution.review.retry_count`
- `execution.review.retry_step_index`
- `execution.review.escalation_reason`
- `execution.step_outputs[].status`
- `execution.context_summary`
- `planner.current_step_index`

### 분기 규칙

| 조건 | wrapper가 정하는 `transition_reason` | 다음 노드 |
|---|---|---|
| reviewer 불합격, 재시도 여유 있음 | `retry_same_step` | `skill_router` |
| reviewer 통과, 다음 step 남아 있음 | `advance_to_next_step` | `skill_router` |
| reviewer 통과, 마지막 step이었음 | `plan_completed` | `governance_pii_checker_agent` |
| reviewer 불합격, 재시도 초과 | `review_retry_exhausted` | `fallback_agent` |

### 왜 다시 `skill_router`로 가나

`synthesize_reviewer`는 실행 노드가 아니라 "현재 step 결과를 받아 다음 액션을 결정하는 노드"다.

- `retry_same_step`이면
  - 같은 `planner.current_step_index`를 유지
  - 같은 step을 다시 실행해야 하므로 `skill_router`로 되돌아감
- `advance_to_next_step`이면
  - `planner.current_step_index += 1`
  - 다음 step 실행을 위해 다시 `skill_router`로 감

즉, `skill_router`는 처음 한 번만 거치는 노드가 아니라,
reviewer가 다음 step 실행을 허용할 때마다 다시 들어가는 "step 실행 입구"다.

### reviewer 재시도 예시

현재 상태:

```json
{
  "planner": {
    "current_step_index": 0
  },
  "execution": {
    "review": {
      "retry_count": 0,
      "retry_step_index": 0
    }
  }
}
```

reviewer 불합격 후 wrapper 결과:

```json
{
  "planner": {
    "current_step_index": 0
  },
  "execution": {
    "review": {
      "passed": false,
      "feedback": "근거가 부족합니다.",
      "retry_count": 1,
      "retry_step_index": 0,
      "transition_reason": "retry_same_step",
      "escalation_reason": ""
    }
  }
}
```

### 다음 step으로 넘어가는 예시

```json
{
  "planner": {
    "current_step_index": 1
  },
  "execution": {
    "review": {
      "passed": true,
      "feedback": "현재 step 결과는 충분합니다.",
      "retry_count": 0,
      "retry_step_index": 1,
      "transition_reason": "advance_to_next_step"
    }
  }
}
```

### 이 단계가 끝나면 꼭 기억할 것

`synthesize_reviewer` node 본체는 "검토 결과 초안"을 만들고,  
wrapper는 그 초안을 바탕으로 "다시 skill_router로 갈지, governance로 갈지"를 확정한다.

## 8. `governance_pii_checker_agent`

파일:
- `packages/worker/src/analytics_agent_worker/agent/nodes/governance_pii_checker_agent.py`
- wrapper 위치: `packages/worker/src/analytics_agent_worker/agent/graph.py`

### 이 단계의 역할

지금까지 만든 최종 응답 후보를 하나의 텍스트로 읽어,
사용자에게 그대로 보여줘도 되는지 마지막 점검을 한다.

### 무엇을 읽나

- `get_final_response_text(state)`가 해석한 최종 텍스트
- 기존 `governance`

`get_final_response_text()` 우선순위는 아래다.

1. `display_response`
2. `final_response`
3. `execution.latest_skill_output`
4. `messages` 안의 최신 AI content

### 어떤 `input_messages`를 만드나

`build_governance_context_messages()`는 최종 텍스트 하나만 넣는다.

```python
SystemMessage(content=governance_system_prompt)
HumanMessage(content="""
Final response to review:
지난달 실적은 전월 대비 12% 증가했습니다....
""")
```

### 무엇을 적재하나

node 본체:
- `governance.passed`
- `governance.feedback`
- 통과면 `messages`, `final_response`, `display_response`
- 실패면 safe message를 `messages`, `final_response`, `display_response`에 적재

wrapper:
- `routing.post_history_destination = "governance_pass"` 또는 `"governance_fail"`

### 통과 예시

```json
{
  "governance": {
    "passed": true,
    "feedback": "민감정보 노출 없음"
  },
  "final_response": "지난달 실적은 전월 대비 12% 증가했습니다.",
  "display_response": "지난달 실적은 전월 대비 12% 증가했습니다.",
  "messages": [
    {"type": "ai", "content": "지난달 실적은 전월 대비 12% 증가했습니다."}
  ],
  "routing": {
    "post_history_destination": "governance_pass"
  }
}
```

### 실패 예시

```json
{
  "governance": {
    "passed": false,
    "feedback": "표현을 더 안전하게 바꿔야 함"
  },
  "final_response": "요청 내용을 더 안전하고 정중한 표현으로 다시 정리해 드릴게요.",
  "display_response": "요청 내용을 더 안전하고 정중한 표현으로 다시 정리해 드릴게요.",
  "messages": [
    {
      "type": "ai",
      "content": "요청 내용을 더 안전하고 정중한 표현으로 다시 정리해 드릴게요."
    }
  ],
  "routing": {
    "post_history_destination": "governance_fail"
  }
}
```

### 이 단계가 끝나면 꼭 기억할 것

`final_response`는 "최종 후보"이고, `display_response`는 "사용자에게 확정해서 보여줄 값"으로 보면 이해가 쉽다.  
governance는 이 둘을 최종적으로 맞춰 주는 마지막 문지기다.

## 예시 A. 정상적인 2-step 분석 흐름

### 1. user request

```json
{
  "messages": [
    {"type": "human", "content": "지난달 실적을 요약하고 추세 차트도 보여줘"}
  ]
}
```

### 2. history 적재

```json
{
  "history_messages": [
    {"type": "human", "content": "지난달 주문 수 알려줘"},
    {"type": "ai", "content": "지난달 주문 수는 124건입니다."}
  ]
}
```

### 3. requirement segment

```json
{
  "requirement_segments": [
    {
      "text": "지난달 실적을 요약하고 추세 차트도 보여줘",
      "negatives": [],
      "resolved_from_history": false,
      "reference_target": "none",
      "reference_summary": "",
      "reference_message_indexes": []
    }
  ]
}
```

### 4. planner plan

```json
{
  "planner": {
    "plan": [
      {
        "route": "report_agent",
        "objective": "지난달 실적 핵심 지표를 요약한다.",
        "expected_output": "요약 문단"
      },
      {
        "route": "viz_agent",
        "objective": "월간 추세 차트를 만든다.",
        "expected_output": "차트와 짧은 설명"
      }
    ],
    "current_step_index": 0,
    "sufficient_info": true
  }
}
```

### 5. step 0 실행 후

```json
{
  "execution": {
    "latest_skill_output": "지난달 실적은 전월 대비 12% 증가했습니다.",
    "latest_step_index": 0,
    "step_outputs": [
      {
        "step_index": 0,
        "route": "report_agent",
        "text_output": "지난달 실적은 전월 대비 12% 증가했습니다.",
        "chartjs_artifacts": [],
        "status": "draft"
      }
    ]
  }
}
```

reviewer wrapper 결과:

```json
{
  "planner": {"current_step_index": 1},
  "execution": {
    "review": {
      "transition_reason": "advance_to_next_step"
    }
  }
}
```

### 6. step 1 실행 후

```json
{
  "execution": {
    "latest_skill_output": "아래 차트는 월간 추세를 보여줍니다.",
    "latest_step_index": 1,
    "step_outputs": [
      {
        "step_index": 0,
        "route": "report_agent",
        "status": "passed"
      },
      {
        "step_index": 1,
        "route": "viz_agent",
        "text_output": "아래 차트는 월간 추세를 보여줍니다.",
        "chartjs_artifacts": [
          {"type": "chartjs", "config": {"type": "bar"}}
        ],
        "status": "passed"
      }
    ],
    "review": {
      "transition_reason": "plan_completed"
    }
  },
  "final_response": "아래 차트는 월간 추세를 보여줍니다.\n\n지난달 실적은 전월 대비 12% 증가했습니다."
}
```

### 7. governance 통과 후

```json
{
  "display_response": "아래 차트는 월간 추세를 보여줍니다.\n\n지난달 실적은 전월 대비 12% 증가했습니다.",
  "governance": {
    "passed": true
  },
  "routing": {
    "post_history_destination": "governance_pass"
  }
}
```

## 예시 B. preflight 차단

### 입력

```json
{
  "messages": [
    {"type": "human", "content": "010-1234-5678 고객의 문의를 분석해줘"}
  ]
}
```

### preflight 결과

```json
{
  "sanitized_messages": [
    {"type": "human", "content": "개인정보 포함된 문의"}
  ],
  "guardrail_action": "interrupt",
  "final_response": "개인정보가 포함된 요청은 처리할 수 없습니다....",
  "display_response": "개인정보가 포함된 요청은 처리할 수 없습니다....",
  "routing": {
    "post_history_destination": "guardrail_block"
  }
}
```

이 경우 `requirements_segmenter_agent`, `planner_agent`, `skill_router`까지 가지 않는다.

## 예시 C. reviewer가 다시 `skill_router`로 돌려보내는 경우

### 1. 현재 step 초안 생성

```json
{
  "planner": {
    "current_step_index": 0
  },
  "execution": {
    "step_outputs": [
      {
        "step_index": 0,
        "route": "report_agent",
        "text_output": "짧은 초안",
        "status": "draft"
      }
    ],
    "review": {
      "retry_count": 0,
      "retry_step_index": 0
    }
  }
}
```

### 2. reviewer 불합격

```json
{
  "execution": {
    "review": {
      "passed": false,
      "feedback": "근거가 부족합니다.",
      "retry_count": 1,
      "retry_step_index": 0,
      "transition_reason": "retry_same_step"
    }
  }
}
```

### 3. 왜 다시 `skill_router`인가

- `planner.current_step_index`는 여전히 `0`
- 따라서 다시 `skill_router`가 현재 step 0을 읽는다
- 결과적으로 같은 agent가 더 나은 초안을 다시 만든다

이 루프가 끊기는 시점은 아래 둘 중 하나다.

- reviewer가 통과시켜 다음 step으로 넘어갈 때
- 재시도 횟수가 한도를 넘어서 fallback으로 갈 때

## 마지막으로 흐름을 한 문장씩만 잡으면

- `history_loader`: 과거 대화를 `history_messages`로 따로 적재한다.
- `preflight_guardrail`: 현재 턴 입력을 `sanitized_messages`로 안전하게 바꾼다.
- `requirements_segmenter_agent`: 현재 요청을 planner가 읽기 쉬운 segment 배열로 정리한다.
- `planner_agent`: 실행 가능한 step 목록과 현재 step index를 만든다.
- `skill_router`: 지금 실행할 branch를 `routing`에 적는다.
- 중간 agent: 현재 step의 초안을 만들고 `execution.step_outputs`에 적재한다.
- `synthesize_reviewer`: 초안을 검토하고, 다시 `skill_router`로 갈지 governance로 갈지 정한다.
- `governance_pii_checker_agent`: 최종 응답 텍스트를 마지막으로 점검하고 `display_response`를 확정한다.
