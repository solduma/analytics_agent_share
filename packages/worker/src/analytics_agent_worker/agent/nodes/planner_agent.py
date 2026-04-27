# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py
# 목적: 분석 요청의 진행 가능 여부와 후속 실행 계획 또는 추가 질문을 planner state로 조립한다.

import json
import time
from enum import Enum
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, create_model

from analytics_agent_worker.agent.graph_state import GraphState, PlannerBranch
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.agent.skill_policy import (
    build_planner_available_options_text,
    get_allowed_planner_branches,
)
from analytics_agent_worker.tools.context_builders import build_current_turn_messages
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import (
    get_execution_state,
    get_history_message_content,
    get_request_context,
)

NODE_NAME = "analysis.planner_agent"
HISTORY_SHORTCUT_SUMMARY_CUES = (
    "요약",
    "정리",
    "표로",
    "표 형식",
    "재구성",
    "다듬",
    "한 줄",
    "한줄",
    "핵심",
    "rewrite",
    "reformat",
)
HISTORY_SHORTCUT_EXECUTION_CUES = (
    "그려",
    "만들어",
    "생성",
    "조회",
    "분석",
    "추세",
    "시각화",
    "차트",
    "그래프",
    "sql",
    "쿼리",
    "export",
    "다운로드",
)


class NormalizedPlannerDecision(BaseModel):
    """그래프가 그대로 소비할 수 있는 planner 판단 결과."""

    sufficient_info: bool
    plan: list[dict[str, Any]] = Field(default_factory=list)
    data_readiness: str
    followup_message: str = ""


def _build_planner_output_model(allowed_branches: list[PlannerBranch]) -> type[BaseModel]:
    """부서별 허용 route만 선택할 수 있는 planner 출력 스키마를 만든다."""
    allowed_route_enum = Enum(
        "AllowedPlannerBranch",
        {route: route for route in allowed_branches},
        type=str,
    )
    step_model = create_model(
        "PlannerStepOutput",
        route=(allowed_route_enum, ...),
        source_segment_indexes=(list[int], Field(default_factory=list)),
        exclusion_filters=(list[str], Field(default_factory=list)),
        rationale=(str, ...),
        objective=(str, ...),
        required_data=(list[str], Field(default_factory=list)),
        expected_output=(str, ...),
    )
    return create_model(
        "PlannerOutput",
        sufficient_info=(bool, ...),
        analysis_goal=(str, ...),
        data_readiness=(str, ...),
        missing_information=(list[str], Field(default_factory=list)),
        clarifying_questions=(list[str], Field(default_factory=list)),
        plan=(list[step_model], Field(default_factory=list)),
    )


def _format_history_reference(state: GraphState, max_messages: int = 4) -> str:
    """Planner가 현재 요청을 해석할 때 필요한 최근 대화만 짧게 정리한다."""
    recent_messages = list(state.get("history_messages") or [])[-max_messages:]
    lines: list[str] = []

    for message in recent_messages:
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            continue

        role = "user" if getattr(message, "type", "") == "human" else "assistant"
        lines.append(f"- {role}: {content.strip()}")

    return "\n".join(lines)


def _build_planner_messages(state: GraphState, system_prompt: str) -> list[SystemMessage | HumanMessage]:
    """Planner 프롬프트 계약에 맞춰 requirement segment 중심 입력을 구성한다."""
    payload_lines: list[str] = []
    hitl_state = state.get("hitl") or {}
    hitl_status = str(hitl_state.get("status", "")).strip().lower()
    edit_instruction = str(hitl_state.get("edit_instruction", "")).strip()
    requirement_segments = list(state.get("requirement_segments") or [])
    if requirement_segments:
        payload_lines.append("Segmented requirements:")
        for index, segment in enumerate(requirement_segments, start=1):
            negatives = ", ".join(segment.get("negatives", [])) or "-"
            resolved_from_history = bool(segment.get("resolved_from_history", False))
            reference_target = str(segment.get("reference_target", "none")).strip() or "none"
            reference_summary = str(segment.get("reference_summary", "")).strip() or "-"
            reference_message_indexes = (
                ", ".join(str(item) for item in segment.get("reference_message_indexes", [])) or "-"
            )
            payload_lines.append(
                f"{index}. text={segment['text']} | negatives={negatives} | "
                f"resolved_from_history={str(resolved_from_history).lower()} | "
                f"reference_target={reference_target} | reference_summary={reference_summary} | "
                f"reference_message_indexes={reference_message_indexes}"
            )
    else:
        current_messages = build_current_turn_messages(state)
        current_content = ""
        if current_messages:
            current_content = str(getattr(current_messages[-1], "content", "")).strip()
        payload_lines.append(f'Current request:\n"{current_content}"')

    history_reference = _format_history_reference(state)
    if history_reference:
        payload_lines.extend(["", "Reference conversation:", history_reference])

    referenced_sections: list[str] = []
    for index, segment in enumerate(requirement_segments, start=1):
        reference_target = str(segment.get("reference_target", "none")).strip() or "none"
        if reference_target == "none":
            continue

        message_lines: list[str] = []
        for message_index in segment.get("reference_message_indexes", []):
            message_content = get_history_message_content(state, int(message_index))
            if not message_content:
                continue
            message_lines.append(f"- history_messages[{message_index}]: {message_content}")

        if not message_lines:
            continue

        section_lines = [f"Segment {index} referenced inputs:"]
        section_lines.append(f"- target={reference_target}")
        reference_summary = str(segment.get("reference_summary", "")).strip()
        if reference_summary:
            section_lines.append(f"- summary={reference_summary}")
        section_lines.extend(message_lines)
        referenced_sections.append("\n".join(section_lines))

    if referenced_sections:
        payload_lines.extend(["", "Referenced history inputs:", "\n\n".join(referenced_sections)])

    if hitl_status == "edit_requested":
        payload_lines.extend(["", "Plan revision requested by user:", f"- edit_instruction={edit_instruction or '-'}"])

    return [
        SystemMessage(content=system_prompt),
        HumanMessage(content="\n".join(payload_lines)),
    ]


def _serialize_normalized_planner_output(
    parsed_result: BaseModel,
    decision: NormalizedPlannerDecision,
) -> str:
    """정규화 이후 planner state와 동일한 값을 JSON 문자열로 직렬화한다."""
    payload = parsed_result.model_dump(mode="json")
    payload["sufficient_info"] = decision.sufficient_info
    payload["plan"] = decision.plan
    payload["data_readiness"] = decision.data_readiness
    return json.dumps(payload, ensure_ascii=False)


def _build_followup_message(parsed_result: BaseModel) -> str:
    """정보 부족 시 사용자에게 보여줄 후속 질문 메시지를 자연스럽게 만든다."""
    payload = parsed_result.model_dump(mode="python")
    missing_information = [str(item).strip() for item in payload.get("missing_information", []) if str(item).strip()]
    clarifying_questions = [str(item).strip() for item in payload.get("clarifying_questions", []) if str(item).strip()]
    data_readiness = str(payload.get("data_readiness", "")).strip()

    lines: list[str] = ["현재 정보가 부족합니다."]
    if data_readiness:
        lines.append(f"- 부족한 부분: {data_readiness}")

    if missing_information or clarifying_questions:
        lines.extend(["", "아래 내용을 참고하여 추가 정보를 입력하면 바로 진행할 수 있습니다."])
        lines.extend(f"- {item} (필수)" for item in missing_information[:1])
        optional_hints = clarifying_questions[:2]
        if optional_hints:
            lines.append("- 추가 확인 정보 (선택)")
            lines.extend(f"  - {hint}" for hint in optional_hints)
    else:
        lines.extend(["", "필요한 조건을 조금만 더 알려주시면 바로 진행할 수 있습니다."])

    return "\n".join(lines)


def _extract_plan_steps(parsed_result: BaseModel) -> list[dict[str, Any]]:
    """Planner structured output을 공용 state용 plan step 목록으로 정규화한다."""
    return [
        {
            "route": str(step.route.value),
            "source_segment_indexes": list(step.source_segment_indexes),
            "exclusion_filters": list(step.exclusion_filters),
            "rationale": step.rationale,
            "objective": step.objective,
            "required_data": list(step.required_data),
            "expected_output": step.expected_output,
        }
        for step in parsed_result.plan
    ]


def _build_default_terminal_report_step(source_step: dict[str, Any] | None = None) -> dict[str, Any]:
    """non-report step 이후에 붙일 기본 report_agent step을 생성한다."""
    source_segment_indexes = list((source_step or {}).get("source_segment_indexes", []) or [])
    exclusion_filters = list((source_step or {}).get("exclusion_filters", []) or [])
    required_data = list((source_step or {}).get("required_data", []) or [])
    if "previous step outputs" not in required_data:
        required_data.append("previous step outputs")
    return {
        "route": "report_agent",
        "source_segment_indexes": source_segment_indexes,
        "exclusion_filters": exclusion_filters,
        "rationale": "앞선 단계 결과를 최종 사용자 설명으로 정리하기 위해 report_agent를 마지막 단계로 고정한다.",
        "objective": "앞선 단계 산출물을 사용자 관점에서 이해하기 쉬운 설명으로 통합한다.",
        "required_data": required_data,
        "expected_output": "최종 설명/요약 보고서",
    }


def _normalize_terminal_report_step(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """plan에 non-report step이 있으면 마지막 report step 하나만 유지한다."""
    normalized_plan = [step for step in plan if isinstance(step, dict)]
    if not normalized_plan:
        return []

    report_steps = [step for step in normalized_plan if str(step.get("route", "")).strip() == "report_agent"]
    non_report_steps = [step for step in normalized_plan if str(step.get("route", "")).strip() != "report_agent"]

    if not non_report_steps:
        return [report_steps[-1]] if report_steps else normalized_plan

    terminal_report_step = (
        report_steps[-1] if report_steps else _build_default_terminal_report_step(non_report_steps[-1])
    )
    return [*non_report_steps, terminal_report_step]


def _should_request_followup(*, sufficient_info: bool, plan: list[dict[str, Any]]) -> bool:
    """Planner 판단이 실행 가능한지 점검해 follow-up 필요 여부를 반환한다."""
    if not sufficient_info:
        return True
    return not plan


def _normalize_planner_decision(parsed_result: BaseModel) -> NormalizedPlannerDecision:
    """Planner 출력이 그래프 계약을 만족하도록 decision 객체 하나로 보정한다."""
    plan = _extract_plan_steps(parsed_result) if bool(parsed_result.sufficient_info) else []
    raw_data_readiness = str(getattr(parsed_result, "data_readiness", "") or "").strip()
    needs_followup = _should_request_followup(
        sufficient_info=bool(parsed_result.sufficient_info),
        plan=plan,
    )
    if needs_followup:
        return NormalizedPlannerDecision(
            sufficient_info=False,
            plan=[],
            data_readiness=raw_data_readiness or "clarification_needed",
            followup_message=_build_followup_message(parsed_result),
        )
    return NormalizedPlannerDecision(
        sufficient_info=True,
        plan=_normalize_terminal_report_step(plan),
        data_readiness=raw_data_readiness or "ready",
        followup_message="",
    )


def _build_history_summary_shortcut_decision(state: GraphState) -> NormalizedPlannerDecision | None:
    """History 기반 후속 요약 요청은 report_agent 단일 step으로 shortcut 처리한다."""
    hitl_state = state.get("hitl") or {}
    hitl_status = str(hitl_state.get("status", "")).strip().lower()
    if hitl_status in {"pending", "awaiting_user_decision", "edit_requested"}:
        return None

    requirement_segments = list(state.get("requirement_segments") or [])
    if not requirement_segments:
        return None

    current_messages = build_current_turn_messages(state)
    current_request = ""
    if current_messages:
        current_request = str(getattr(current_messages[-1], "content", "")).strip().lower()
    if not current_request:
        return None

    has_summary_cue = any(cue in current_request for cue in HISTORY_SHORTCUT_SUMMARY_CUES)
    has_execution_cue = any(cue in current_request for cue in HISTORY_SHORTCUT_EXECUTION_CUES)
    if not has_summary_cue or has_execution_cue:
        return None

    if not all(
        str(segment.get("reference_target", "none")).strip() == "assistant_response" for segment in requirement_segments
    ):
        return None

    shortcut_plan: list[dict[str, Any]] = []
    for index, segment in enumerate(requirement_segments, start=1):
        message_indexes = [int(item) for item in segment.get("reference_message_indexes", [])]
        if not message_indexes:
            return None

        referenced_messages = [get_history_message_content(state, message_index) for message_index in message_indexes]
        if not any(referenced_messages):
            return None

        shortcut_plan.append(
            {
                "route": "report_agent",
                "source_segment_indexes": [index],
                "exclusion_filters": list(segment.get("negatives", [])),
                "rationale": "이 요청은 이전 assistant 응답을 바탕으로 한 후속 요약/구조화 작업이므로 report_agent가 바로 처리할 수 있다.",
                "objective": segment["text"],
                "required_data": ["referenced assistant response"],
                "expected_output": "참조된 assistant 응답을 현재 요청 형식에 맞게 정리한 결과",
            }
        )

    return NormalizedPlannerDecision(
        sufficient_info=True,
        plan=shortcut_plan,
        data_readiness="대화 내 참조된 assistant 응답이 이미 확보되어 있어 바로 정리할 수 있다.",
        followup_message="",
    )


def _build_planner_state(
    parsed_result: BaseModel,
    decision: NormalizedPlannerDecision,
) -> dict[str, Any]:
    """Planner 상태 블록을 정규화된 decision 기준으로 구성한다."""
    return {
        "analysis_plan": _serialize_normalized_planner_output(parsed_result, decision),
        "plan": decision.plan,
        "sufficient_info": decision.sufficient_info,
        "data_readiness": decision.data_readiness,
        "followup_message": decision.followup_message,
        "current_step_index": 0,
    }


def _build_review_state(state: GraphState, decision: NormalizedPlannerDecision) -> dict[str, Any]:
    """Planner 이후 review 상태를 한곳에서 초기화한다."""
    existing_review = get_execution_state(state)["review"]
    if decision.sufficient_info:
        retry_count = 0
        retry_step_index = 0
    else:
        retry_count = int(existing_review.get("retry_count", 0))
        retry_step_index = int(existing_review.get("retry_step_index", 0))

    return {
        "feedback": "",
        "passed": False,
        "retry_count": retry_count,
        "retry_step_index": retry_step_index,
        "escalation_reason": "",
        "transition_reason": "",
    }


def _build_planner_response(
    state: GraphState,
    parsed_result: BaseModel,
    decision: NormalizedPlannerDecision,
    run_total_tokens: int,
) -> dict[str, Any]:
    """Planner node 최종 response를 한곳에서 조립한다."""
    response: dict[str, Any] = {
        "planner": _build_planner_state(parsed_result, decision),
        "execution": {
            "review": _build_review_state(state, decision),
        },
        "run_total_tokens": run_total_tokens,
    }
    if decision.sufficient_info:
        return response

    return {
        **response,
        "routing": {
            "post_history_destination": "planner_followup",
        },
        "final_response": decision.followup_message,
        "messages": [AIMessage(content=decision.followup_message)],
    }


def planner_agent_node(llm_config: LLMConfig):
    """Planner 결과를 그래프 공용 state 형태로 정리하는 LangGraph 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    system_prompt_template = read_prompt_text("nodes.planner_agent")

    async def node(state: GraphState) -> dict[str, Any]:
        # 1) 요청 컨텍스트와 부서별 planner 계약을 준비한다.
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()
        allowed_branches = get_allowed_planner_branches(department_id)
        planner_output_model = _build_planner_output_model(allowed_branches)
        structured_llm = llm.with_structured_output(
            planner_output_model,
            include_raw=True,
        )
        system_prompt = system_prompt_template.format(
            options=build_planner_available_options_text(allowed_branches),
            route_options="|".join(allowed_branches),
        )
        shortcut_decision = _build_history_summary_shortcut_decision(state)

        log_agent_event(
            level="DEBUG",
            event="node_start",
            user_id=user_id,
            department_id=department_id,
            run_id=run_id,
            thread_id=thread_id,
            node=NODE_NAME,
            status="running",
            duration_ms=0,
        )

        try:
            if shortcut_decision is not None:
                parsed_shortcut = planner_output_model.model_validate(
                    {
                        "sufficient_info": True,
                        "analysis_goal": "이전 assistant 응답을 현재 후속 요청 형식에 맞게 정리한다",
                        "data_readiness": shortcut_decision.data_readiness,
                        "missing_information": [],
                        "clarifying_questions": [],
                        "plan": shortcut_decision.plan,
                    }
                )
                duration_ms = int((time.perf_counter() - started_at) * 1000)
                log_agent_event(
                    level="DEBUG",
                    event="node_end",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="ok",
                    duration_ms=duration_ms,
                    run_total_tokens=run_total_tokens,
                    shortcut="history_backed_report",
                    **build_agent_response_log_kwargs(parsed_shortcut),
                )
                return _build_planner_response(
                    state,
                    parsed_shortcut,
                    shortcut_decision,
                    run_total_tokens,
                )

            # 2) 현재 요청과 이미 추출된 컨텍스트를 planner 입력으로 조립한다.
            input_messages = _build_planner_messages(state, system_prompt)
            result = await structured_llm.ainvoke(input_messages)
            parsed_result = result["parsed"]
            raw_result = result["raw"]
            parsing_error = result.get("parsing_error")
            if parsing_error is not None:
                raise parsing_error

            prompt_tokens, completion_tokens, total_tokens = extract_usage(raw_result)
            run_total_tokens += total_tokens
            duration_ms = int((time.perf_counter() - started_at) * 1000)

            # 3) downstream graph가 바로 분기할 수 있게 planner 결과를 공용 state로 변환한다.
            decision = _normalize_planner_decision(parsed_result)

            log_agent_event(
                level="DEBUG",
                event="node_end",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="ok",
                duration_ms=duration_ms,
                model=llm_config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                run_total_tokens=run_total_tokens,
                **build_agent_response_log_kwargs(parsed_result),
            )

            return _build_planner_response(
                state,
                parsed_result,
                decision,
                run_total_tokens,
            )
        except Exception as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            log_agent_event(
                level="ERROR",
                event="error",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="error",
                duration_ms=duration_ms,
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    return node
