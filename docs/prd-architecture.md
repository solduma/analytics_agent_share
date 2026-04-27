# PRD: LangGraph Architecture Standardization

**Status:** Active Draft  
**Date:** 2026-04-07  
**Source of Truth:** [docs/langgraph.mmd](/Users/a453866/Python/analytics_agent/docs/langgraph.mmd), [graph.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/graph.py)  
**Scope:** `packages/core/`, `packages/worker/`, `docs/langgraph.mmd`, `docs/langgraph_v0.0.2.svg`

---

## 0. Canonical Node Set

현재 표준 메인 그래프에서 허용하는 실행 노드는 아래 18개로 고정한다.

- `history_loader`
- `preflight_guardrail`
- `requirements_segmenter_agent`
- `planner_agent`
- `skill_router`
- `semantic_extractor`
- `auth_check`
- `report_agent`
- `files_agent`
- `export_agent`
- `viz_agent`
- `sqldb_agent`
- `query_agent`
- `in_house_model_agent`
- `synthesize_reviewer`
- `fallback_agent`
- `governance_pii_checker_agent`
- `history_saver`

추가 설명은 아래와 같다.

- `START`와 `END`는 LangGraph 예약 경계 노드다.
- `customer_query`, `guardrail_block_message`, `planner_followup_message`, `access_deny_message`, `final_response` 같은 개념명은 현재 표준 메인 그래프의 실행 노드가 아니다.
- 사용자 응답은 별도 `message` 종료 노드가 아니라 현재 상태를 정리한 뒤 `history_saver`에서 확정된다.

---

## 1. Background

이 문서는 `analytics-agent`의 현재 LangGraph 메인 파이프라인을 문서화하고, 다이어그램과 구현 간의 차이를 없애기 위한 기준을 정의한다.

가장 우선하는 기준은 아래 두 가지다.

- [docs/langgraph.mmd](/Users/a453866/Python/analytics_agent/docs/langgraph.mmd)
- [graph.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/graph.py)

본문 서술이 다이어그램 또는 코드와 충돌하면, 다이어그램과 코드의 공통 부분을 정답으로 간주한다.

현재 표준 파이프라인의 상위 흐름은 아래와 같다.

`START -> history_loader -> preflight_guardrail -> requirements_segmenter_agent -> planner_agent -> skill_router`

이후 경로는 요청 유형과 검토 결과에 따라 아래처럼 나뉜다.

- 가드레일 차단 시 즉시 `history_saver`로 종료한다.
- planner가 정보 부족으로 판단하면 즉시 `history_saver`로 종료한다.
- skill router가 실행 브랜치를 고른 뒤 각 브랜치 결과는 `synthesize_reviewer`로 모인다.
- reviewer는 같은 스텝 재시도, 다음 스텝 진행, 재시도 소진 시 fallback, 최종 통과 시 governance 진입 중 하나를 결정한다.
- `fallback_agent`는 최종 실패 설명을 만든 뒤에도 반드시 `governance_pii_checker_agent`를 거친다.
- 모든 종료 응답은 최종적으로 `history_saver -> END`로 수렴한다.

---

## 2. Standard Pipeline

### 2.1 Entry Flow

표준 시작 흐름은 아래와 같다.

`START -> history_loader -> preflight_guardrail`

각 단계의 역할은 다음과 같다.

- `history_loader`: 기존 스레드 이력과 현재 요청에 필요한 대화 문맥을 불러온다.
- `preflight_guardrail`: 최신 사용자 입력을 정제하고, 즉시 차단해야 할 민감 요청이나 사전 차단 케이스를 판정한다.

### 2.2 Guardrail Decision

`preflight_guardrail`는 아래 두 경로로만 분기한다.

- `guardrail_action=interrupt -> history_saver`
- `pass -> requirements_segmenter_agent`

해석 규칙은 다음과 같다.

- 별도의 `guardrail_block_message` 노드는 존재하지 않는다.
- 차단 응답의 내용은 `preflight_guardrail`가 상태에 반영하고, 실제 종료는 `history_saver`가 담당한다.
- 따라서 guardrail 차단도 일반 종료 규칙과 동일하게 `history_saver -> END`를 따른다.

### 2.3 Requirement Segmentation and Planning

guardrail을 통과한 요청은 아래 흐름으로 이동한다.

`requirements_segmenter_agent -> planner_agent`

각 노드의 역할은 다음과 같다.

- `requirements_segmenter_agent`: 현재 요청을 실행 가능한 요구사항 단위로 정리한다.
- `planner_agent`: 실행 계획을 수립하고 현재 정보만으로 진행 가능한지 함께 판단한다.

### 2.4 Planner Decision

`planner_agent`는 아래 두 경로로만 분기한다.

- `sufficient_info=false -> history_saver`
- `sufficient_info=true -> skill_router`

중요한 해석은 다음과 같다.

- 현재 표준 구조에는 `planner_followup_message` 같은 별도 종료 노드가 없다.
- planner가 추가 정보가 필요하다고 판단하면, 그 안내 응답은 planner 상태를 바탕으로 `history_saver` 경로에서 확정된다.
- planner 정보 부족 응답은 reviewer나 governance를 거치지 않는다.

### 2.5 Skill Routing

`skill_router`는 현재 planner step의 대상 브랜치를 선택한다.

가능한 경로는 다음과 같다.

- `report_agent`
- `files_agent`
- `export_agent`
- `viz_agent`
- `semantic_extractor`
- `history_saver` (`no selected branch` 또는 미지원 분기)

브랜치 규칙은 다음과 같다.

- `report_agent`, `files_agent`, `export_agent`, `viz_agent`는 직접 실행 브랜치다.
- `sqldb_agent`, `query_agent`, `in_house_model_agent`는 직접 진입하지 않고, 먼저 `semantic_extractor`를 거친다.
- 라우팅 결과가 비어 있거나 지원하지 않는 경우 즉시 `history_saver`로 종료한다.

### 2.6 Direct Execution Branches

직접 실행 브랜치의 표준 흐름은 아래와 같다.

- `skill_router -> report_agent -> synthesize_reviewer`
- `skill_router -> files_agent -> synthesize_reviewer`
- `skill_router -> export_agent -> synthesize_reviewer`
- `skill_router -> viz_agent -> synthesize_reviewer`

이 브랜치들은 라우팅 직후 실제 작업을 수행하고, 결과 품질 검토를 위해 reviewer로 전달된다.

### 2.7 Semantic Extraction and Authorization

구조화된 실행 맥락이나 권한 확인이 필요한 브랜치는 아래 공통 흐름을 따른다.

`skill_router -> semantic_extractor -> auth_check`

각 노드의 역할은 다음과 같다.

- `semantic_extractor`: 선택된 브랜치의 실행 payload와 branch-specific context를 구성한다.
- `auth_check`: 해당 payload를 기준으로 권한, 지원 여부, 요청 준비 상태를 점검한다.

그 뒤의 분기는 다음과 같다.

- `unauthorized or unsupported -> history_saver`
- `authorized: sqldb_agent -> sqldb_agent`
- `authorized: query_agent -> query_agent`
- `authorized: in_house_model_agent -> in_house_model_agent`

중요한 해석은 다음과 같다.

- 현재 표준 구조에는 `access_deny_message`가 없다.
- 권한 부족 또는 미지원 응답도 `auth_check` 결과를 바탕으로 `history_saver`에서 종료된다.

### 2.8 Authorized Execution Branches

인가를 통과한 후의 표준 흐름은 아래와 같다.

- `semantic_extractor -> auth_check -> sqldb_agent -> synthesize_reviewer`
- `semantic_extractor -> auth_check -> query_agent -> synthesize_reviewer`
- `semantic_extractor -> auth_check -> in_house_model_agent -> synthesize_reviewer`

이 세 브랜치는 reviewer 이전의 마지막 실행 노드다.

### 2.9 Reviewer Loop

모든 실행 브랜치 결과는 `synthesize_reviewer`로 모인다.

현재 reviewer의 표준 분기 규칙은 아래와 같다.

- `transition_reason=retry_same_step -> skill_router`
- `transition_reason=advance_to_next_step -> skill_router`
- `transition_reason=review_retry_exhausted -> fallback_agent`
- `transition_reason=plan_completed or other terminal pass -> governance_pii_checker_agent`

핵심 의미는 다음과 같다.

- reviewer는 planner step의 품질을 검토하고 다음 액션을 결정한다.
- `retry_same_step`은 같은 step 재실행을 의미한다.
- `advance_to_next_step`은 다음 planner step으로 넘어가기 위해 다시 `skill_router`로 돌아감을 의미한다.
- reviewer는 planner로 직접 되돌아가지 않는다.
- 최대 재시도 횟수는 코드 기준 `MAX_REVIEW_RETRY = 3`이다.

### 2.10 Fallback and Governance

fallback과 governance의 표준 흐름은 아래와 같다.

- `synthesize_reviewer -> fallback_agent -> governance_pii_checker_agent`
- `synthesize_reviewer -> governance_pii_checker_agent`

각 노드의 역할은 다음과 같다.

- `fallback_agent`: reviewer 재시도가 소진된 경우, 막힌 step과 대안을 사용자에게 설명할 응답을 정리한다.
- `governance_pii_checker_agent`: 최종 응답 표현이 안전한지 점검하고 필요 시 fail-safe 응답으로 재작성한다.

중요한 제약은 다음과 같다.

- reviewer를 지난 응답은 반드시 governance를 거친다.
- fallback 경로도 governance를 우회하지 않는다.
- governance 이후에는 반드시 `history_saver`로 이동한다.

### 2.11 Termination Rule

현재 표준 종료 흐름은 하나로 수렴한다.

`history_saver -> END`

`history_saver`의 역할은 다음과 같다.

- 현재 턴의 메시지와 결과 상태를 저장한다.
- 사용자에게 반환할 `final_response`를 상태 기준으로 확정한다.
- streaming 관점에서도 최종 텍스트 출력의 기준 노드 역할을 한다.

즉, 현재 메인 그래프에서 사용자 응답의 마지막 책임 노드는 별도 `message` 노드가 아니라 `history_saver`다.

---

## 3. Canonical Transition Table

현재 문서 기준의 표준 전이 표는 아래와 같다.

| From | Condition | To |
|---|---|---|
| `START` | always | `history_loader` |
| `history_loader` | always | `preflight_guardrail` |
| `preflight_guardrail` | `guardrail_action=interrupt` | `history_saver` |
| `preflight_guardrail` | `pass` | `requirements_segmenter_agent` |
| `requirements_segmenter_agent` | always | `planner_agent` |
| `planner_agent` | `sufficient_info=false` | `history_saver` |
| `planner_agent` | `sufficient_info=true` | `skill_router` |
| `skill_router` | `report_agent` | `report_agent` |
| `skill_router` | `files_agent` | `files_agent` |
| `skill_router` | `export_agent` | `export_agent` |
| `skill_router` | `viz_agent` | `viz_agent` |
| `skill_router` | `sqldb_agent / query_agent / in_house_model_agent` | `semantic_extractor` |
| `skill_router` | `no selected branch` | `history_saver` |
| `semantic_extractor` | always | `auth_check` |
| `auth_check` | `unauthorized or unsupported` | `history_saver` |
| `auth_check` | `authorized: sqldb_agent` | `sqldb_agent` |
| `auth_check` | `authorized: query_agent` | `query_agent` |
| `auth_check` | `authorized: in_house_model_agent` | `in_house_model_agent` |
| `report_agent` | always | `synthesize_reviewer` |
| `files_agent` | always | `synthesize_reviewer` |
| `export_agent` | always | `synthesize_reviewer` |
| `viz_agent` | always | `synthesize_reviewer` |
| `sqldb_agent` | always | `synthesize_reviewer` |
| `query_agent` | always | `synthesize_reviewer` |
| `in_house_model_agent` | always | `synthesize_reviewer` |
| `synthesize_reviewer` | `retry_same_step` | `skill_router` |
| `synthesize_reviewer` | `advance_to_next_step` | `skill_router` |
| `synthesize_reviewer` | `review_retry_exhausted` | `fallback_agent` |
| `synthesize_reviewer` | `plan_completed or terminal pass` | `governance_pii_checker_agent` |
| `fallback_agent` | always | `governance_pii_checker_agent` |
| `governance_pii_checker_agent` | `pass or rewritten fail-safe response` | `history_saver` |
| `history_saver` | always | `END` |

---

## 4. Removed Or Non-Canonical Concepts

아래 항목은 과거 문서나 개념 설명에는 등장할 수 있지만, 현재 메인 그래프의 표준 실행 노드나 표준 전이로 보지 않는다.

- `intent_classifier`
- `basic_chat`
- `planner_info_check` 별도 노드
- `guardrail_block_message`
- `planner_followup_message`
- `access_deny_message`
- `final_response` 별도 종료 노드
- `governance_failure_response` 별도 종료 노드

해석 원칙은 다음과 같다.

- planner의 정보 충분성 판단은 `planner_agent` 내부 판단이다.
- 차단, 추가 정보 요청, 권한 부족, 미지원 응답은 별도 종료 노드 없이 `history_saver` 경로로 종료된다.
- governance 실패도 별도 종료 노드가 아니라 governance가 정리한 안전한 응답을 `history_saver`에서 확정하는 방식으로 처리한다.

---

## 5. Alignment With Current Code

현재 구현은 문서와 아래 지점에서 정렬되어 있다.

- `_route_after_guardrail()`은 guardrail interrupt를 `history_saver`로 보낸다.
- `_route_after_planner()`는 `sufficient_info`에 따라 `skill_router` 또는 `history_saver`로 보낸다.
- `_route_after_skill_router()`는 direct branch 또는 `semantic_extractor` 또는 `history_saver`로 보낸다.
- `_route_after_auth()`는 unauthorized/unsupported를 `history_saver`로 보낸다.
- `_route_after_reviewer()`는 `skill_router`, `fallback_agent`, `governance_pii_checker_agent` 중 하나로 보낸다.
- `fallback_agent`는 항상 `governance_pii_checker_agent`로 연결된다.
- `governance_pii_checker_agent` 다음은 항상 `history_saver`다.

문서 유지 원칙은 다음과 같다.

- 새로운 노드나 분기가 추가되면 먼저 `graph.py`와 `langgraph.mmd`를 함께 갱신한다.
- 그 다음 이 문서를 갱신해 노드 집합, 전이 표, 해석 규칙을 맞춘다.
- SVG 산출물은 마지막에 `langgraph.mmd` 기준으로 재생성한다.

---

## 6. Goals

1. 실제 코드 구조를 [docs/langgraph.mmd](/Users/a453866/Python/analytics_agent/docs/langgraph.mmd) 와 동일하게 유지한다.
2. 메인 그래프의 종료 책임을 `history_saver` 중심으로 일관되게 유지한다.
3. reviewer loop와 fallback 경로를 문서, 다이어그램, 코드에서 동일하게 표현한다.
4. 미지원/권한 부족/정보 부족 응답을 별도 가상 노드가 아니라 실제 종료 경로 기준으로 설명한다.
5. branch별 책임과 state contract를 표준화한다.
6. 모든 노드가 동일한 구조적 로깅 규칙을 따른다.
