from typing import Any

from analytics_agent_worker.agent.graph_state import (
    AuthProbeState,
    ExecutionState,
    ExecutionStepOutput,
    GovernanceState,
    GraphState,
    HitlState,
    PlannerPlanStep,
    RoutingState,
)
from analytics_agent_worker.agent.skill_policy import get_allowed_planner_branches


def get_request_context(state: GraphState) -> tuple[str, str | None, str, str, int]:
    """노드 로그와 토큰 누적 계산에 필요한 요청 식별자를 한 번에 꺼낸다."""
    return (
        str(state.get("user_id", "unknown")),
        str(state["department_id"]) if state.get("department_id") is not None else None,
        str(state.get("run_id", "unknown")),
        str(state.get("thread_id", "unknown")),
        int(state.get("run_total_tokens", 0)),
    )


def get_history_message_content(state: GraphState, message_index: int) -> str:
    """history_messages 기준 인덱스로 텍스트 메시지 내용을 안전하게 반환한다."""
    history_messages = list(state.get("history_messages") or [])
    if message_index < 0 or message_index >= len(history_messages):
        return ""
    content = getattr(history_messages[message_index], "content", None)
    if not isinstance(content, str):
        return ""
    return content.strip()


def get_requirement_segments_for_step(
    state: GraphState, step: PlannerPlanStep | dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """현재 planner step이 참조하는 requirement segment 목록을 반환한다."""
    current_step = step or get_current_planner_step(state)
    if current_step is None:
        return []

    requirement_segments = list(state.get("requirement_segments") or [])
    resolved_segments: list[dict[str, Any]] = []
    for raw_index in current_step.get("source_segment_indexes", []):
        segment_index = int(raw_index) - 1
        if segment_index < 0 or segment_index >= len(requirement_segments):
            continue
        segment = requirement_segments[segment_index]
        if isinstance(segment, dict):
            resolved_segments.append(segment)
    return resolved_segments


def _get_latest_ai_message_content(state: GraphState) -> str:
    """상태에 누적된 AI 메시지 중 가장 최근 텍스트를 반환한다."""
    for message in reversed(list(state.get("messages") or [])):
        if getattr(message, "type", "") != "ai":
            continue
        content = str(getattr(message, "content", "") or "").strip()
        if content:
            return content
    return ""


_STEP_ARTIFACT_KEYS = ("sqldb", "chartjs", "query", "sql_query", "file", "export", "in_house")


def _empty_step_artifacts() -> dict[str, list[dict[str, Any]]]:
    """ExecutionStepOutput.artifacts 기본 버킷을 반환한다."""
    return {
        "sqldb": [],
        "chartjs": [],
        "query": [],
        "sql_query": [],
        "file": [],
        "export": [],
        "in_house": [],
    }


def _normalize_step_artifacts(raw_artifacts: Any) -> dict[str, list[dict[str, Any]]]:
    """ExecutionStepOutput.artifacts를 공통 스키마로 정규화한다."""
    normalized = _empty_step_artifacts()
    if isinstance(raw_artifacts, dict):
        for key in _STEP_ARTIFACT_KEYS:
            raw_items = raw_artifacts.get(key)
            if not isinstance(raw_items, list):
                continue
            normalized[key] = [item for item in raw_items if isinstance(item, dict)]
    return normalized


def _normalize_step_text_output(raw_text_output: Any) -> str:
    """ExecutionStepOutput.text_output를 공통 규칙으로 정규화한다."""
    normalized = str(raw_text_output or "").strip()
    return normalized or "(empty)"


def _normalize_execution_step_output(raw_output: Any) -> ExecutionStepOutput | None:
    """실행 step output 하나를 공통 스키마로 정규화한다."""
    if not isinstance(raw_output, dict):
        return None

    route = str(raw_output.get("route", "")).strip()
    text_output = _normalize_step_text_output(raw_output.get("text_output"))

    artifacts = _normalize_step_artifacts(raw_output.get("artifacts"))
    legacy_chartjs = raw_output.get("chartjs_artifacts")
    if isinstance(legacy_chartjs, list) and not artifacts["chartjs"]:
        artifacts["chartjs"] = [item for item in legacy_chartjs if isinstance(item, dict)]

    status = str(raw_output.get("status", "draft")).strip() or "draft"
    if status not in {"draft", "passed"}:
        status = "draft"

    return {
        "step_index": int(raw_output.get("step_index", -1)),
        "route": route,
        "objective": str(raw_output.get("objective", "")).strip(),
        "expected_output": str(raw_output.get("expected_output", "")).strip(),
        "text_output": text_output,
        "artifacts": artifacts,
        "status": status,
    }


def get_execution_state(state: GraphState) -> ExecutionState:
    """실행 관련 중첩 상태를 기본값과 함께 반환한다."""
    raw_execution = state.get("execution") or {}
    raw_review = raw_execution.get("review") or {}
    raw_step_outputs = raw_execution.get("step_outputs") or []
    normalized_step_outputs: list[ExecutionStepOutput] = []
    if isinstance(raw_step_outputs, list):
        for raw_output in raw_step_outputs:
            normalized_output = _normalize_execution_step_output(raw_output)
            if normalized_output is None:
                continue
            normalized_step_outputs.append(normalized_output)
    return {
        "context_summary": str(raw_execution.get("context_summary", "")).strip(),
        "latest_step_index": int(raw_execution.get("latest_step_index", -1)),
        "step_outputs": normalized_step_outputs,
        "review": {
            "feedback": str(raw_review.get("feedback", "")).strip(),
            "passed": bool(raw_review.get("passed", False)),
            "retry_count": int(raw_review.get("retry_count", 0)),
            "retry_step_index": int(raw_review.get("retry_step_index", 0)),
            "escalation_reason": str(raw_review.get("escalation_reason", "")).strip(),
            "transition_reason": str(raw_review.get("transition_reason", "")).strip(),
        },
    }


def get_routing_state(state: GraphState) -> RoutingState:
    """라우팅 관련 중첩 상태를 기본값과 함께 반환한다."""
    raw_routing = state.get("routing") or {}
    return {
        "entry_route": str(raw_routing.get("entry_route", "")).strip(),
        "selected_branch": str(raw_routing.get("selected_branch", "")).strip(),
        "skill_route": str(raw_routing.get("skill_route", "")).strip(),
        "rationale": str(raw_routing.get("rationale", "")).strip(),
        "auth_status": str(raw_routing.get("auth_status", "")).strip(),
        "post_history_destination": str(raw_routing.get("post_history_destination", "")).strip(),
    }


def get_governance_state(state: GraphState) -> GovernanceState:
    """거버넌스 관련 중첩 상태를 기본값과 함께 반환한다."""
    raw_governance = state.get("governance") or {}
    return {
        "passed": bool(raw_governance.get("passed", False)),
        "feedback": str(raw_governance.get("feedback", "")).strip(),
    }


def get_hitl_state(state: GraphState) -> HitlState:
    """HITL 중첩 상태를 기본값과 함께 반환한다."""
    raw_hitl = state.get("hitl") or {}
    allowed_decisions = raw_hitl.get("allowed_decisions")
    normalized_allowed_decisions = (
        [str(item).strip() for item in allowed_decisions if str(item).strip()]
        if isinstance(allowed_decisions, list)
        else []
    )
    return {
        "stage": str(raw_hitl.get("stage", "")).strip(),
        "status": str(raw_hitl.get("status", "")).strip(),
        "request_id": str(raw_hitl.get("request_id", "")).strip(),
        "allowed_decisions": normalized_allowed_decisions,
        "decision": str(raw_hitl.get("decision", "")).strip(),
        "edit_instruction": str(raw_hitl.get("edit_instruction", "")).strip(),
        "question": str(raw_hitl.get("question", "")).strip(),
        "plan_preview": str(raw_hitl.get("plan_preview", "")).strip(),
        "plan_note": raw_hitl.get("plan_note") if isinstance(raw_hitl.get("plan_note"), dict) else {},
    }


def get_auth_probe_state(state: GraphState) -> AuthProbeState:
    """Auth probe 중첩 상태를 기본값과 함께 반환한다."""
    raw_probe = state.get("auth_probe") or {}
    return {
        "branch": str(raw_probe.get("branch", "")).strip(),
        "check": bool(raw_probe.get("check", raw_probe.get("checked", False))),
        "deny_reason": str(raw_probe.get("deny_reason", "")).strip(),
    }


def get_planner_state(state: GraphState) -> dict[str, Any]:
    """Planner 중첩 상태를 기본값과 함께 반환한다."""
    raw_planner = state.get("planner") or {}
    return {
        "analysis_plan": str(raw_planner.get("analysis_plan", "")).strip(),
        "plan": list(raw_planner.get("plan") or []),
        "sufficient_info": bool(raw_planner.get("sufficient_info", False)),
        "data_readiness": str(raw_planner.get("data_readiness", "")).strip(),
        "followup_message": str(raw_planner.get("followup_message", "")).strip(),
        "current_step_index": int(raw_planner.get("current_step_index", 0)),
    }


def get_current_planner_step(state: GraphState) -> PlannerPlanStep | None:
    """현재 planner index가 가리키는 step을 반환한다."""
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    current_step_index = int(planner_state["current_step_index"])
    if not isinstance(plan, list) or current_step_index < 0 or current_step_index >= len(plan):
        return None
    current_step = plan[current_step_index]
    return current_step if isinstance(current_step, dict) else None


def resolve_allowed_planner_branches(state: GraphState) -> list[str]:
    """요청 상태 기준으로 허용된 planner branch 목록을 한 곳에서 계산한다."""
    return list(get_allowed_planner_branches(state.get("department_id")))


def get_execution_step_output(state: GraphState, step_index: int) -> ExecutionStepOutput | None:
    """특정 step index에 해당하는 execution step output을 반환한다."""
    for output in get_execution_state(state)["step_outputs"]:
        if int(output["step_index"]) == step_index:
            return output
    return None


def get_current_execution_step_output(state: GraphState) -> ExecutionStepOutput | None:
    """현재 planner step index에 해당하는 execution step output을 반환한다."""
    current_step = get_current_planner_step(state)
    if current_step is None:
        return None
    step_index = int(get_planner_state(state)["current_step_index"])
    return get_execution_step_output(state, step_index)


def get_latest_execution_step_output(state: GraphState) -> ExecutionStepOutput | None:
    """latest_step_index 우선 규칙으로 최신 execution step output을 반환한다."""
    execution_state = get_execution_state(state)
    latest_step_index = int(execution_state["latest_step_index"])
    if latest_step_index >= 0:
        latest_by_index = get_execution_step_output(state, latest_step_index)
        if latest_by_index is not None:
            return latest_by_index

    step_outputs = list(execution_state["step_outputs"])
    if not step_outputs:
        return None
    return max(step_outputs, key=lambda output: int(output["step_index"]))


def get_viz_anchor_execution_step_output(state: GraphState) -> ExecutionStepOutput | None:
    """차트 artifact를 가진 viz step output 중 최종 anchor로 쓸 항목을 반환한다."""
    for output in get_execution_state(state)["step_outputs"]:
        if output["route"] != "viz_agent":
            continue
        artifacts = output.get("artifacts") or {}
        if isinstance(artifacts, dict) and list(artifacts.get("chartjs") or []):
            return output
    return None


def upsert_current_execution_step_output(
    state: GraphState,
    *,
    text_output: str = "",
    artifacts: dict[str, list[dict[str, Any]]] | None = None,
    status: str = "draft",
) -> list[ExecutionStepOutput]:
    """현재 planner step에 대응하는 execution step output을 추가 또는 갱신한다."""
    current_step = get_current_planner_step(state)
    current_step_index = int(get_planner_state(state)["current_step_index"])
    existing_outputs = list(get_execution_state(state)["step_outputs"])
    normalized_text_output = _normalize_step_text_output(text_output)
    normalized_artifacts = _normalize_step_artifacts(artifacts)

    next_output: ExecutionStepOutput = {
        "step_index": current_step_index,
        "route": str((current_step or {}).get("route", "")).strip(),
        "objective": str((current_step or {}).get("objective", "")).strip(),
        "expected_output": str((current_step or {}).get("expected_output", "")).strip(),
        "text_output": normalized_text_output,
        "artifacts": normalized_artifacts,
        "status": "passed" if status == "passed" else "draft",
    }

    updated_outputs: list[ExecutionStepOutput] = []
    replaced = False
    for output in existing_outputs:
        if int(output["step_index"]) == current_step_index:
            updated_outputs.append(next_output)
            replaced = True
            continue
        updated_outputs.append(output)

    if not replaced:
        updated_outputs.append(next_output)

    updated_outputs.sort(key=lambda item: int(item["step_index"]))
    return updated_outputs


def mark_execution_step_output_status(
    state: GraphState,
    *,
    step_index: int,
    status: str,
) -> list[ExecutionStepOutput]:
    """특정 step output의 상태를 갱신한다."""
    normalized_status = "passed" if status == "passed" else "draft"
    updated_outputs: list[ExecutionStepOutput] = []
    for output in get_execution_state(state)["step_outputs"]:
        if int(output["step_index"]) != step_index:
            updated_outputs.append(output)
            continue
        updated_outputs.append(
            {
                **output,
                "status": normalized_status,
            }
        )
    return updated_outputs


def build_step_outputs_summary(
    state: GraphState,
    *,
    include_text_output: bool = True,
) -> str:
    """누적 step outputs를 step 순서대로 요약한 문자열을 만든다."""
    lines: list[str] = []
    for output in get_execution_state(state)["step_outputs"]:
        step_lines = [
            f"- step_index={output['step_index']}",
            f"- route={output['route'] or '-'}",
            f"- objective={output['objective'] or '-'}",
            f"- expected_output={output['expected_output'] or '-'}",
            f"- status={output['status']}",
        ]
        artifacts = output.get("artifacts") or {}
        chart_count = len(list((artifacts or {}).get("chartjs") or []))
        query_count = len(list((artifacts or {}).get("query") or []))
        if chart_count > 0:
            step_lines.append(f"- chart_count={chart_count}")
        if query_count > 0:
            step_lines.append(f"- query_count={query_count}")
        if include_text_output and output["text_output"]:
            step_lines.append(f"- text_output={output['text_output']}")
        lines.append("\n".join(step_lines))
    return "\n\n".join(lines)


def select_previous_passed_step_text_outputs(state: GraphState) -> list[dict[str, Any]]:
    """현재 step 이전의 passed step에서 carry-forward할 text_output 목록을 반환한다."""
    current_step_index = int(get_planner_state(state)["current_step_index"])
    selected: list[dict[str, Any]] = []
    for output in get_execution_state(state)["step_outputs"]:
        if output.get("status") != "passed":
            continue
        step_index = int(output.get("step_index", -1))
        if step_index >= current_step_index:
            continue
        text_output = str(output.get("text_output", "")).strip()
        if not text_output:
            continue
        selected.append(
            {
                "step_index": step_index,
                "route": str(output.get("route", "")).strip(),
                "text_output": text_output,
            }
        )
    selected.sort(key=lambda item: int(item["step_index"]))
    return selected


def get_final_response_text(state: GraphState) -> str:
    """state에서 최종 응답 후보 텍스트를 우선순위에 따라 반환한다."""
    final_response = str(state.get("final_response") or "").strip()
    if final_response:
        return final_response

    latest_step_output = get_latest_execution_step_output(state)
    if latest_step_output is not None:
        text_output = str(latest_step_output.get("text_output") or "").strip()
        if text_output:
            return text_output

    return _get_latest_ai_message_content(state)


def get_display_response_text(state: GraphState) -> str:
    """state에서 외부 출력용 응답 텍스트를 우선순위에 따라 반환한다."""
    display_response = str(state.get("display_response") or "").strip()
    if display_response:
        return display_response
    return get_final_response_text(state)


def compose_display_response_text(state: GraphState, *, fallback_text: str = "") -> str:
    """display_response는 final_response의 파생값으로만 사용한다."""
    final_response = get_final_response_text(state)
    return final_response or str(fallback_text or "").strip()


def build_route_artifacts_for_step(
    *,
    route: str,
    chartjs_artifacts: list[dict[str, Any]] | None = None,
    query_artifacts: list[dict[str, Any]] | None = None,
    sqldb_artifacts: list[dict[str, Any]] | None = None,
    file_artifacts: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """route별 step artifacts payload를 생성한다."""
    artifacts = _empty_step_artifacts()
    normalized_route = str(route or "").strip()

    if normalized_route == "viz_agent":
        artifacts["chartjs"] = [item for item in list(chartjs_artifacts or []) if isinstance(item, dict)]
        return artifacts

    if normalized_route == "sqldb_agent":
        artifacts["sqldb"] = [item for item in list(sqldb_artifacts or []) if isinstance(item, dict)]
        return artifacts

    if normalized_route == "query_agent":
        artifacts["query"] = [item for item in list(query_artifacts or []) if isinstance(item, dict)]
        return artifacts

    if normalized_route == "files_agent":
        artifacts["file"] = [item for item in list(file_artifacts or []) if isinstance(item, dict)]
        return artifacts

    return artifacts
