# Files Agent Role + Runtime Scope Execution Plan (Current Architecture, 2026-04-24)

> 목적: `files_agent` 역할/라우팅 정의를 저장소 전체에서 일치시키고, 현재 코드 구조에서 실제로 실행 가능한 방식으로 파일 분석 범위를 `xlsx/xls/csv/txt + pandas 기반 간단 집계`로 고정한다.

---

## 0) 현재 구조 기준선 (팩트)

- 현재 `files_agent`는 DeepAgents/subagent 런타임이 아니라 `make_llm_state_node(...)` 기반 LLM 노드다.
- worker 의존성에 `deepagents`, `pandas`가 명시돼 있지 않다.
- `GraphState`에 `uploaded_files`가 없다.
- `ChatRequest`(core/api 계약)에 업로드 파일 전달 필드가 없다.
- UI는 spontaneous upload를 허용하지만, 현재 `/chat/stream` payload에는 파일 메타데이터를 포함하지 않는다.

즉, 기존 플랜의 "DeepAgents를 바로 files_agent 실행기로 연결" 가정은 현재 상태에서 즉시 실행 불가다.

---

## 1) Decision Lock (이번 작업 고정 원칙)

- `files_agent` 이름은 유지한다. rename 없음.
- LangGraph 토폴로지(`graph.py` 경로/분기)는 변경하지 않는다.
- `plan_approval_gate`의 approve/edit/reject 프로토콜은 유지한다.
- `AVAILABLE OPTIONS: {options}`를 기준으로 route 설명을 단일 소스에서 동기화한다.
- `files_agent` 업무 범위는 다음으로 제한한다.
  - 입력: `.xlsx`, `.xls`, `.csv`, `.txt`
  - 처리: pandas 기반 컬럼 점검, 결측/타입 점검, groupby 집계, 단순 정렬/필터, top-N, 요약
  - 비허용: 예측/회귀/클러스터링/최적화/시뮬레이션, pandas 외 수치/통계/ML 라이브러리
- 처리 불가 요청은 예외 대신 `text_output`에 불가 사유/대안 제시 후 reviewer로 판정 위임한다.

---

## 2) In Scope / Out of Scope

### In Scope

- `files_agent` 역할 문구 정렬 (`skill_policy`, planner/approval/files prompt, 관련 문서)
- planner가 `files_agent`를 고정 1순위가 아닌 의존성 기반으로 선택하도록 규칙 정렬
- 업로드 파일 메타데이터를 UI -> API -> worker -> GraphState로 전달하는 최소 계약 추가
- `files_agent` 런타임 가드레일(허용 확장자/허용 연산/허용 라이브러리) 적용
- `execution.step_outputs` 계약(`text_output`, `artifacts.file`) 준수
- 테스트 보강 (`planner`, `routing`, `files_agent`, `synthesize_reviewer_agent`)

### Out of Scope

- `skill_router` 분기 매핑 정책 변경
- `plan_approval_gate` 의사결정 UX 재설계
- export 다운로드 파이프라인 완성
- pandas 범위를 넘어서는 고급 분석 기능 추가
- DeepAgents 전면 도입(이번 단계에서는 선택적 adapter 설계만 허용)

---

## 3) Canonical Source of Truth

### Route 정의 단일 소스

- `packages/worker/src/analytics_agent_worker/agent/skill_policy.py`
  - `PLANNER_ROUTE_DEFINITIONS`
  - `build_planner_available_options_text(...)`

### `{options}` 주입 지점

- `packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py`
- `packages/worker/src/analytics_agent_worker/agent/nodes/plan_approval_gate.py`
- `packages/worker/src/analytics_agent_worker/tools/report_tools.py`
- `packages/worker/src/analytics_agent_worker/tools/node_utils.py` (`build_analysis_context_messages`)

### files_agent 실행 지점

- `packages/worker/src/analytics_agent_worker/agent/nodes/files_agent.py`
- `packages/worker/src/analytics_agent_worker/tools/node_utils.py`

### 계약/전달 지점

- `packages/core/src/analytics_agent_core/state.py`
- `packages/api/src/analytics_agent_api/main.py`
- `packages/worker/src/analytics_agent_worker/agent/worker.py`
- `packages/worker/src/analytics_agent_worker/agent/graph_state.py`
- `packages/ui/src/analytics_agent_ui/app.py`

---

## 4) Subagent 병렬 실행 설계 (중복 최소화)

아래는 write scope를 겹치지 않게 고정한 분업안이다.

1. **Subagent A — 계약/전달 계층**
- 소유 파일:
  - `packages/core/src/analytics_agent_core/state.py`
  - `packages/api/src/analytics_agent_api/main.py`
  - `packages/worker/src/analytics_agent_worker/agent/worker.py`
  - `packages/worker/src/analytics_agent_worker/agent/graph_state.py`
- 책임:
  - `uploaded_files` 계약 타입 추가
  - `/chat/stream` -> worker 호출 파라미터 전달
  - `_build_graph_input`/GraphState에 파일 메타데이터 주입

2. **Subagent B — planner/policy/prompt 정렬**
- 소유 파일:
  - `packages/worker/src/analytics_agent_worker/agent/skill_policy.py`
  - `prompts/nodes/planner_agent_system.md`
  - `prompts/nodes/plan_approval_gate_edit_interpreter_system.md`
  - `prompts/nodes/files_agent_system.md`
- 책임:
  - `files_agent` 역할 경계 문구 통일
  - pandas 범위 밖 요청 처리 규칙 명시
  - mixed-intent 예시 갱신

3. **Subagent C — files_agent 런타임 가드레일**
- 소유 파일:
  - `packages/worker/src/analytics_agent_worker/agent/nodes/files_agent.py`
  - `packages/worker/src/analytics_agent_worker/tools/node_utils.py` (필요 최소 수정)
  - (신규 가능) `packages/worker/src/analytics_agent_worker/tools/files_runtime.py`
- 책임:
  - 허용 확장자/허용 라이브러리/허용 연산 가드레일 구현
  - 불가 요청을 `text_output`으로 표준화
  - `artifacts.file` 계약 준수

4. **Subagent D — UI 업로드 브리지**
- 소유 파일:
  - `packages/ui/src/analytics_agent_ui/app.py`
  - `packages/ui/src/analytics_agent_ui/.chainlit/config.toml` (정책상 필요 시)
- 책임:
  - user message의 업로드 파일 메타데이터를 `/chat/stream` payload에 포함
  - 허용 파일 타입 정책을 런타임 가드레일과 정합화

5. **Subagent E — 테스트/검증**
- 소유 파일:
  - `tests/unit/test_planner_agent.py`
  - `tests/unit/test_planner_routing.py`
  - `tests/unit/test_synthesize_reviewer_agent.py`
  - `tests/unit/test_plan_approval_gate.py` (필요 시)
  - (신규) `tests/unit/test_files_agent.py`
- 책임:
  - 시나리오 테스트 추가 및 기존 테스트 갱신
  - 파일 타입/범위 제한/불가 응답/reviewer 연동 검증

6. **Subagent F — 문서 동기화**
- 소유 파일:
  - `docs/skill_router_intent_flow.md`
  - `docs/prd-architecture.md`
  - `docs/state_graph.mmd` (필요 시)
  - 본 계획 문서
- 책임:
  - 구현 기준과 문서 표현 드리프트 제거

### 병렬 실행 규칙

- A/B/C는 동시 시작 가능.
- D는 A의 payload 필드 명세 확정 이후 머지.
- E는 A/B/C 결과를 받아 최종 확정.
- F는 코드 머지 직전/직후에 일괄 반영.
- 동일 파일을 2개 subagent가 동시에 수정하지 않는다.

---

## 5) 구현 단계 (실행 순서)

### Phase 1 — 계약 먼저 고정 (A)

Checklist:
- [ ] `ChatRequest` 계열에 업로드 파일 메타 필드 추가
- [ ] API -> worker 경로로 `uploaded_files` 전달
- [ ] worker `_build_graph_input`에서 state 주입
- [ ] `GraphState`에 `uploaded_files` 필드 추가

완료 기준:
- planner/files_agent가 state에서 파일 메타 정보를 읽을 수 있다.

### Phase 2 — 역할/프롬프트 정렬 (B)

Checklist:
- [ ] `skill_policy.PLANNER_ROUTE_DEFINITIONS`의 `files_agent` 설명을 범위 기반으로 재작성
- [ ] planner prompt에 "고정 1순위 아님 + 의존성 기반 순서" 명시
- [ ] planner prompt에 "pandas 범위 밖 요청 시 불가 사유 + 대안 제시" 명시
- [ ] approval interpreter/files prompt를 동일 톤으로 동기화

완료 기준:
- `{options}`를 보는 모든 경로에서 의미 불일치가 없다.

### Phase 3 — files_agent 런타임 가드레일 (C)

Checklist:
- [ ] 입력 파일 확장자 allowlist 적용 (`xlsx/xls/csv/txt`)
- [ ] pandas-only 실행 규칙 적용 (비허용 import 차단)
- [ ] 간단 집계 범위 밖 요청은 예외 대신 표준 불가 응답으로 반환
- [ ] `execution.step_outputs` + `artifacts.file` 계약 유지

완료 기준:
- 정상/불가/오류 케이스가 reviewer 루프와 충돌 없이 동작한다.

### Phase 4 — UI 브리지 정합 (D)

Checklist:
- [ ] 업로드 파일 메타를 `/chat/stream` payload에 포함
- [ ] UI 허용 타입 정책과 worker 가드레일 정합 점검

완료 기준:
- 실제 업로드 파일이 planner/files_agent 컨텍스트로 전달된다.

### Phase 5 — 테스트/문서 정리 (E+F)

Checklist:
- [ ] 신규 `test_files_agent.py` 추가
- [ ] 기존 planner/routing/reviewer 테스트 갱신
- [ ] 문서에서 구버전 경로/가정(예: `analysis_subgraph.py`, 즉시 DeepAgents 도입)을 제거

---

## 6) Test / Verification Plan

1. `uv run pytest tests/unit/test_planner_agent.py`
- 파일 기반 요청에서 `files_agent` 포함 여부 검증
- `files_agent`가 반드시 0번 step이라는 가정 금지

2. `uv run pytest tests/unit/test_planner_routing.py`
- `files_agent`가 중간 step이어도 reviewer 루프가 정상 순환하는지 검증

3. `uv run pytest tests/unit/test_files_agent.py`
- 허용 확장자/비허용 확장자 검증
- pandas 외 라이브러리 차단 검증
- 범위 밖 요청 시 `text_output` 불가 사유/대안 포함 검증

4. `uv run pytest tests/unit/test_synthesize_reviewer_agent.py`
- files_agent 불가 응답이 retry/fallback 경로와 충돌 없는지 검증

5. 정적 점검
- `uv run ruff check --fix`
- `uv run ruff format`
- `uv run pyright`

---

## 7) Definition of Done

- `files_agent` 역할 정의가 policy/prompt/doc 전반에서 단일 의미로 정렬됨
- planner는 `files_agent`를 의존성 기반으로 유연하게 배치함
- `{options}` 설명이 planner/approval/툴 컨텍스트에서 일치함
- 업로드 파일 메타가 UI -> API -> worker -> GraphState로 전달됨
- `files_agent`가 `xlsx/xls/csv/txt + pandas 간단 집계` 범위로 제한됨
- 범위 밖 요청은 불가 사유 + 대안을 `text_output`으로 반환함
- reviewer 재시도/종료 정책(`MAX_REVIEW_RETRY=3`)과 호환됨
- 신규/기존 테스트가 통과하고 린트/타입체크 통과함

---

## 8) 리스크 및 완화

1. UI에서 업로드 파일 메타 추출 방식이 세션/버전별로 달라질 수 있음
- 완화: Phase 1에서 계약 타입만 먼저 확정하고, Phase 4에서 UI 구현을 독립 검증

2. pandas-only 제약이 너무 엄격하면 정상 요청도 과차단될 수 있음
- 완화: "허용 연산 목록"을 테스트 케이스로 먼저 고정한 뒤 구현

3. route 설명 문구가 다른 컨텍스트에서 재복제될 위험
- 완화: 설명 원천은 `skill_policy`로 고정하고 prompt는 `{options}` 주입 중심 유지

---

## 9) Optional Phase (Future)

DeepAgents 도입은 별도 RFC로 분리한다.

- 조건:
  - 의존성 승인 (`deepagents`, `pandas`)
  - 샌드박스 실행 정책/보안 검토
  - `files_runtime` adapter 인터페이스 확정
- 원칙:
  - 기본 계약(`text_output`, `artifacts.file`, reviewer 연동)을 깨지 않는 방식으로 교체 가능해야 함

