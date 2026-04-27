from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from analytics_agent_worker.agent.graph_state import GraphState, PlannerPlanStep
from analytics_agent_worker.agent.skill_policy import build_planner_available_options_text
from analytics_agent_worker.tools.state_accessors import (
    build_step_outputs_summary,
    get_auth_probe_state,
    get_current_execution_step_output,
    get_current_planner_step,
    get_execution_state,
    get_final_response_text,
    get_history_message_content,
    get_latest_execution_step_output,
    get_planner_state,
    get_requirement_segments_for_step,
    get_routing_state,
    get_viz_anchor_execution_step_output,
    resolve_allowed_planner_branches,
    select_previous_passed_step_text_outputs,
)


def _append_section(lines: list[str], title: str, value: Any) -> None:
    """값이 있을 때만 공통 섹션 포맷으로 줄 목록에 추가한다."""
    text = str(value).strip()
    if not text:
        return
    if lines:
        lines.append("")
    lines.append(title)
    lines.append(text)


def _build_requester_context_lines(state: GraphState) -> list[str]:
    """사용자 식별 컨텍스트를 공통 포맷으로 반환한다."""
    if not state.get("user_id") and not state.get("department_id"):
        return []
    return [
        "Requester context:",
        f"user_id={state.get('user_id', 'unknown')} | department_id={state.get('department_id', '-')}",
    ]


def _build_requirement_segment_lines(state: GraphState) -> list[str]:
    """요구사항 세그먼트를 LLM 컨텍스트용 문자열 라인으로 정규화한다."""
    requirement_segments = list(state.get("requirement_segments") or [])
    if not requirement_segments:
        return []

    lines = ["Segmented requirements:"]
    for index, segment in enumerate(requirement_segments, start=1):
        negatives = ", ".join(segment.get("negatives", [])) or "-"
        resolved_from_history = bool(segment.get("resolved_from_history", False))
        reference_target = str(segment.get("reference_target", "none")).strip() or "none"
        reference_summary = str(segment.get("reference_summary", "")).strip() or "-"
        reference_message_indexes = ", ".join(str(item) for item in segment.get("reference_message_indexes", [])) or "-"
        lines.append(
            f"{index}. text={segment['text']} | negatives={negatives} | "
            f"resolved_from_history={str(resolved_from_history).lower()} | "
            f"reference_target={reference_target} | reference_summary={reference_summary} | "
            f"reference_message_indexes={reference_message_indexes}"
        )
    return lines


def build_current_turn_messages(state: GraphState) -> list:
    """LLM 입력에 사용할 현재 턴 sanitized 메시지만 반환한다."""
    return list(state.get("sanitized_messages") or [])


def build_input_messages(state: GraphState, system_prompt: str = "") -> list:
    """과거 history와 현재 턴 sanitized 입력을 LLM 호출 직전에만 합친다."""
    history_messages = list(state.get("history_messages") or [])
    current_messages = build_current_turn_messages(state)
    input_messages = [*history_messages, *current_messages]

    if system_prompt:
        return [SystemMessage(content=system_prompt), *input_messages]
    return input_messages


def build_referenced_history_context(state: GraphState, *, step: PlannerPlanStep | dict[str, Any] | None = None) -> str:
    """현재 step이 의존하는 history 메시지를 report/fallback 입력용 문자열로 조립한다."""
    referenced_sections: list[str] = []
    seen_indexes: set[int] = set()

    for segment in get_requirement_segments_for_step(state, step):
        reference_target = str(segment.get("reference_target", "none")).strip() or "none"
        if reference_target == "none":
            continue

        reference_summary = str(segment.get("reference_summary", "")).strip()
        message_indexes = [int(index) for index in segment.get("reference_message_indexes", [])]
        message_lines: list[str] = []
        for message_index in message_indexes:
            if message_index in seen_indexes:
                continue
            message_content = get_history_message_content(state, message_index)
            if not message_content:
                continue
            seen_indexes.add(message_index)
            message_lines.append(f"[history_messages[{message_index}]] {message_content}")

        if not message_lines:
            continue

        section_lines = [f"- target={reference_target}"]
        if reference_summary:
            section_lines.append(f"- summary={reference_summary}")
        section_lines.extend(f"- message={line}" for line in message_lines)
        referenced_sections.append("\n".join(section_lines))

    return "\n\n".join(referenced_sections)


def build_analysis_context_summary(state: GraphState) -> str:
    """후속 리뷰/거버넌스 노드에 넘길 분석 결과 중심 요약문을 만든다."""
    lines: list[str] = []
    execution_state = get_execution_state(state)

    routing_state = get_routing_state(state)
    if routing_state["skill_route"]:
        lines.append(f"Current skill route: {routing_state['skill_route']}")

    latest_step_output = ""
    current_step_index = int(get_planner_state(state)["current_step_index"])

    current_step_output = None
    for output in execution_state["step_outputs"]:
        if int(output["step_index"]) == current_step_index:
            current_step_output = output
            break

    if current_step_output is not None:
        latest_step_output = str(current_step_output.get("text_output") or "").strip()

    if not latest_step_output:
        passed_outputs = sorted(
            [output for output in execution_state["step_outputs"] if output.get("status") == "passed"],
            key=lambda output: int(output["step_index"]),
            reverse=True,
        )
        for output in passed_outputs:
            latest_step_output = str(output.get("text_output") or "").strip()
            if latest_step_output:
                break

    _append_section(lines, "Latest step output:", latest_step_output or "(empty)")

    # Branch prompt에서 passed step text를 별도 주입하므로,
    # context_summary의 누적 섹션은 메타 정보만 유지해 중복을 줄인다.
    step_outputs_summary = build_step_outputs_summary(state, include_text_output=False)
    if step_outputs_summary:
        if lines:
            lines.append("")
        lines.append("Accumulated step outputs:")
        lines.append(step_outputs_summary)

    return "\n".join(lines).strip()


def build_analysis_context_messages(state: GraphState) -> list[HumanMessage]:
    """부서별 허용 branch 범위만 전달하는 간단한 운영 컨텍스트를 조립한다."""
    lines: list[str] = []
    allowed_branches = resolve_allowed_planner_branches(state)

    lines.extend(_build_requester_context_lines(state))

    if lines:
        lines.append("")
    lines.append("Allowed planner branches:")
    lines.append(build_planner_available_options_text(allowed_branches) or "-")

    if not lines:
        return []

    return [HumanMessage(content="\n".join(lines))]


def build_planner_step_context_messages(state: GraphState) -> list[HumanMessage]:
    """현재 planner step 자체를 실행 agent 입력 중심으로 조립한다."""
    current_step = get_current_planner_step(state)
    if current_step is None:
        return []

    lines = ["Current planner step:"]
    lines.append(f"objective={current_step.get('objective', '')}")
    lines.append(f"expected_output={current_step.get('expected_output', '')}")
    lines.append(f"required_data={', '.join(current_step.get('required_data', [])) or '-'}")
    lines.append(f"route={current_step.get('route', '')}")
    lines.append(
        "source_segment_indexes="
        + (", ".join(str(index) for index in current_step.get("source_segment_indexes", [])) or "-")
    )
    lines.append(f"exclusion_filters={', '.join(current_step.get('exclusion_filters', [])) or '-'}")
    referenced_history = build_referenced_history_context(state, step=current_step)
    _append_section(lines, "Referenced history inputs:", referenced_history)
    return [HumanMessage(content="\n".join(lines))]


def build_planner_step_input_messages(state: GraphState, system_prompt: str) -> list[BaseMessage]:
    """실행 agent용 입력을 system prompt + current planner step만으로 구성한다."""
    return [SystemMessage(content=system_prompt), *build_planner_step_context_messages(state)]


def build_branch_execution_context_messages(state: GraphState) -> list[HumanMessage]:
    """현재 branch 실행에 필요한 최소 carry-forward 컨텍스트만 조립한다."""
    lines: list[str] = []
    execution_state = get_execution_state(state)
    review_state = execution_state["review"]
    routing_state = get_routing_state(state)
    current_step = get_current_planner_step(state)
    selected_branch = routing_state["selected_branch"] or str((current_step or {}).get("route", "")).strip()

    _append_section(lines, "Execution context summary:", execution_state["context_summary"])
    _append_section(lines, "Previous reviewer feedback:", review_state.get("feedback", ""))

    if selected_branch in {"sqldb_agent", "query_agent", "in_house_model_agent"}:
        _append_section(lines, "Semantic extraction:", state.get("semantic_extraction", ""))

    if selected_branch == "sqldb_agent":
        _append_section(lines, "SQL reference context:", state.get("sql_reference_context", ""))

    if selected_branch in {"sqldb_agent", "query_agent", "in_house_model_agent"}:
        auth_probe = get_auth_probe_state(state)
        _append_section(lines, "Auth check:", "pass" if auth_probe["check"] else "deny")
        if not auth_probe["check"] and auth_probe["deny_reason"]:
            _append_section(
                lines,
                "Auth/API deny reason:",
                auth_probe["deny_reason"],
            )

    previous_passed_texts = select_previous_passed_step_text_outputs(state)
    if previous_passed_texts:
        formatted = "\n".join(
            f"- [Step {item['step_index']}][{item['route'] or '-'}] {item['text_output']}"
            for item in previous_passed_texts
        )
        _append_section(lines, "Previous passed step texts:", formatted)

    if not lines:
        return []
    return [HumanMessage(content="\n".join(lines))]


def build_requirement_segment_context_messages(state: GraphState) -> list[HumanMessage]:
    """semantic_extractor가 requirement_segments와 negatives를 직접 보도록 조립한다."""
    requirement_segment_lines = _build_requirement_segment_lines(state)
    if not requirement_segment_lines:
        return []
    return [HumanMessage(content="\n".join(requirement_segment_lines))]


def build_synthesis_review_context_messages(state: GraphState) -> list[HumanMessage]:
    """synthesize_reviewer용으로 현재 step 검토에 필요한 최소 컨텍스트만 조립한다."""
    lines: list[str] = []
    execution_state = get_execution_state(state)
    review_state = execution_state["review"]
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    current_plan_index = int(planner_state["current_step_index"])
    if isinstance(plan, list) and 0 <= current_plan_index < len(plan):
        current_step = plan[current_plan_index]
        if isinstance(current_step, dict):
            _append_section(
                lines,
                "Current planner step:",
                "\n".join(
                    [
                        f"objective={current_step.get('objective', '')}",
                        f"expected_output={current_step.get('expected_output', '')}",
                        f"required_data={', '.join(current_step.get('required_data', [])) or '-'}",
                        f"route={current_step.get('route', '')}",
                        "source_segment_indexes="
                        + (", ".join(str(index) for index in current_step.get("source_segment_indexes", [])) or "-"),
                        f"exclusion_filters={', '.join(current_step.get('exclusion_filters', [])) or '-'}",
                    ]
                ),
            )

    review_retry_count = int(review_state.get("retry_count", 0))
    review_retry_step_index = review_state.get("retry_step_index")
    if review_retry_count > 0 and review_retry_step_index == current_plan_index:
        _append_section(lines, "Current review retry count:", str(review_retry_count))

    _append_section(lines, "Previous reviewer feedback:", review_state.get("feedback", ""))
    current_step_output = get_current_execution_step_output(state)
    if current_step_output is not None:
        current_artifacts = current_step_output.get("artifacts") or {}
        current_chart_count = len(list((current_artifacts or {}).get("chartjs") or []))
        current_query_artifacts = list((current_artifacts or {}).get("query") or [])
        current_query_count = len(current_query_artifacts)
        _append_section(
            lines,
            "Current step output:",
            "\n".join(
                [
                    f"status={current_step_output['status']}",
                    f"text_output={current_step_output['text_output'] or '-'}",
                    f"chart_count={current_chart_count}",
                    f"query_count={current_query_count}",
                ]
            ),
        )
        current_query_sql_values = [
            str(item.get("query_sql") or "").strip()
            for item in current_query_artifacts
            if str(item.get("query_sql") or "").strip()
        ]
        if current_query_sql_values:
            current_query_lines = []
            for index, sql in enumerate(current_query_sql_values[:4], start=1):
                current_query_lines.append(f"[{index}]")
                current_query_lines.append(sql)
            if len(current_query_sql_values) > 4:
                current_query_lines.append(f"... (+{len(current_query_sql_values) - 4} more)")
            _append_section(lines, "Current step sql_query artifacts:", "\n\n".join(current_query_lines))
    else:
        latest_step_output = get_latest_execution_step_output(state)
        if latest_step_output is not None:
            latest_artifacts = latest_step_output.get("artifacts") or {}
            latest_chart_count = len(list((latest_artifacts or {}).get("chartjs") or []))
            latest_query_count = len(list((latest_artifacts or {}).get("query") or []))
            _append_section(
                lines,
                "Latest step output:",
                "\n".join(
                    [
                        f"step_index={latest_step_output['step_index']}",
                        f"status={latest_step_output['status']}",
                        f"text_output={latest_step_output['text_output'] or '-'}",
                        f"chart_count={latest_chart_count}",
                        f"query_count={latest_query_count}",
                    ]
                ),
            )
        else:
            _append_section(lines, "Latest step output:", "(empty)")

    step_outputs_summary = build_step_outputs_summary(state)
    _append_section(lines, "Previous step outputs summary:", step_outputs_summary)

    # For viz_agent steps, include only current step artifacts for chart existence validation.
    if isinstance(plan, list) and 0 <= current_plan_index < len(plan):
        current_step = plan[current_plan_index]
        if isinstance(current_step, dict) and current_step.get("route") == "viz_agent":
            chartjs_artifacts = []
            if current_step_output is not None:
                current_artifacts = current_step_output.get("artifacts") or {}
                chartjs_artifacts = list((current_artifacts or {}).get("chartjs") or [])
            if chartjs_artifacts:
                chart_summaries = [
                    f"  - title={a.get('title', '?')!r}, type={a.get('config', {}).get('type', '?')!r}, "
                    f"datasets={len(a.get('config', {}).get('data', {}).get('datasets', []))}"
                    for a in chartjs_artifacts
                ]
                _append_section(
                    lines,
                    "Generated chart artifacts:",
                    "\n".join(chart_summaries),
                )
            else:
                _append_section(lines, "Generated chart artifacts:", "(none — chart generation produced no output)")

    if not lines:
        return []

    return [HumanMessage(content="\n".join(lines))]


def build_final_synthesis_context_messages(state: GraphState) -> list[HumanMessage]:
    """Plan 완료 시 누적 step outputs를 최종 응답으로 합성하기 위한 입력을 조립한다."""
    lines: list[str] = []
    planner_state = get_planner_state(state)

    _append_section(lines, "Planner analysis goal:", planner_state.get("analysis_plan", ""))
    _append_section(
        lines,
        "Passed step text outputs:",
        "\n".join(
            f"- [Step {item['step_index']}][{item['route'] or '-'}] {item['text_output']}"
            for item in select_previous_passed_step_text_outputs(state)
        ),
    )

    viz_anchor_output = get_viz_anchor_execution_step_output(state)
    if viz_anchor_output is not None:
        _append_section(
            lines,
            "Viz anchor text (must remain verbatim in the final response):",
            viz_anchor_output["text_output"],
        )

    current_step_output = get_current_execution_step_output(state)
    if current_step_output is not None:
        current_artifacts = current_step_output.get("artifacts") or {}
        current_query_artifacts = list((current_artifacts or {}).get("query") or [])
        current_query_sql_values = [
            str(item.get("query_sql") or "").strip()
            for item in current_query_artifacts
            if str(item.get("query_sql") or "").strip()
        ]
        _append_section(
            lines,
            "Current terminal step output:",
            "\n".join(
                [
                    f"route={current_step_output['route'] or '-'}",
                    f"text_output={current_step_output['text_output'] or '-'}",
                    f"chart_count={len(list((current_artifacts or {}).get('chartjs') or []))}",
                    f"query_count={len(current_query_artifacts)}",
                ]
            ),
        )
        if current_query_sql_values:
            current_query_lines = []
            for index, sql in enumerate(current_query_sql_values[:4], start=1):
                current_query_lines.append(f"[{index}]")
                current_query_lines.append(sql)
            if len(current_query_sql_values) > 4:
                current_query_lines.append(f"... (+{len(current_query_sql_values) - 4} more)")
            _append_section(lines, "Current terminal sql_query artifacts:", "\n\n".join(current_query_lines))

    return [HumanMessage(content="\n".join(lines).strip())] if lines else []


def build_fallback_context_messages(state: GraphState) -> list[HumanMessage]:
    """fallback_agent가 막힌 단계와 현재까지의 결과를 설명할 수 있게 컨텍스트를 조립한다."""
    lines: list[str] = []
    planner_state = get_planner_state(state)
    current_step = get_current_planner_step(state)
    execution_state = get_execution_state(state)
    review_state = execution_state["review"]

    if current_step is not None:
        _append_section(
            lines,
            "Blocked planner step:",
            "\n".join(
                [
                    f"objective={current_step.get('objective', '')}",
                    f"expected_output={current_step.get('expected_output', '')}",
                    f"required_data={', '.join(current_step.get('required_data', [])) or '-'}",
                    f"route={current_step.get('route', '')}",
                    "source_segment_indexes="
                    + (", ".join(str(index) for index in current_step.get("source_segment_indexes", [])) or "-"),
                    f"exclusion_filters={', '.join(current_step.get('exclusion_filters', [])) or '-'}",
                ]
            ),
        )

    _append_section(lines, "Current planner step index:", str(planner_state["current_step_index"]))
    _append_section(lines, "Reviewer feedback:", review_state.get("feedback", ""))
    _append_section(lines, "Reviewer escalation reason:", review_state.get("escalation_reason", ""))
    latest_step_output = get_latest_execution_step_output(state)
    if latest_step_output is not None:
        _append_section(
            lines,
            "Latest step output:",
            "\n".join(
                [
                    f"step_index={latest_step_output['step_index']}",
                    f"route={latest_step_output['route'] or '-'}",
                    f"status={latest_step_output['status']}",
                    f"text_output={latest_step_output['text_output'] or '-'}",
                ]
            ),
        )
    else:
        _append_section(lines, "Latest step output:", "(empty)")
    _append_section(lines, "Referenced history inputs:", build_referenced_history_context(state, step=current_step))

    step_outputs_summary = build_step_outputs_summary(state)
    if step_outputs_summary:
        _append_section(
            lines,
            "Accumulated step outputs:",
            step_outputs_summary,
        )

    if not lines:
        return []
    return [HumanMessage(content="\n".join(lines))]


def build_governance_context_messages(state: GraphState, system_prompt: str = "") -> list[BaseMessage]:
    """최종 응답 텍스트만 대상으로 governance 검토 입력을 조립한다."""
    final_response = get_final_response_text(state)
    lines = ["Final response to review:"]
    lines.append(final_response or "(empty)")
    if system_prompt:
        return [SystemMessage(content=system_prompt), HumanMessage(content="\n".join(lines))]
    return [HumanMessage(content="\n".join(lines))]
