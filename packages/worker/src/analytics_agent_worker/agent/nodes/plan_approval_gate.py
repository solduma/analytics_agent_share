# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/plan_approval_gate.py
# 목적: planner가 만든 실행 계획에 대해 사용자 승인(HITL)을 받고, edit_instruction을 planner state patch로 반영한다.

import json
import time
import uuid
from enum import Enum
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt
from pydantic import BaseModel, Field, create_model

from analytics_agent_worker.agent.graph_state import GraphState, PlannerBranch
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.agent.skill_policy import (
    build_planner_available_options_text,
    get_allowed_planner_branches,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_planner_state, get_request_context

NODE_NAME = "analysis.plan_approval_gate"
UI_ALLOWED_DECISIONS = ["approve", "reject"]
RESUME_ALLOWED_DECISIONS = ["approve", "edit", "reject"]
REJECT_FINAL_MESSAGE = "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."


class _InterpreterPatch(BaseModel):
    sufficient_info: bool
    analysis_goal: str = ""
    data_readiness: str
    missing_information: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    plan: list[dict[str, Any]] = Field(default_factory=list)


def _is_executable_plan(planner_state: dict[str, Any]) -> bool:
    """Skill router로 바로 넘길 수 있는 planner 상태인지 판단한다."""
    plan = planner_state.get("plan")
    return bool(planner_state.get("sufficient_info")) and isinstance(plan, list) and len(plan) > 0


def _parse_analysis_plan_payload(planner_state: dict[str, Any]) -> dict[str, Any]:
    """planner.analysis_plan(JSON 문자열)에서 부족 정보 힌트를 복원한다."""
    raw_analysis_plan = str(planner_state.get("analysis_plan", "")).strip()
    if not raw_analysis_plan:
        return {}
    try:
        payload = json.loads(raw_analysis_plan)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _format_list(items: list[str]) -> str:
    values = [str(item).strip() for item in items if str(item).strip()]
    return ", ".join(values) if values else "-"


def _truncate_text(text: str, *, max_chars: int) -> str:
    value = str(text).strip()
    if len(value) <= max_chars:
        return value
    return f"{value[:max_chars].rstrip()}..."


def _compact_items(items: list[str], *, max_items: int, max_chars: int) -> list[str]:
    compacted: list[str] = []
    for item in items:
        value = str(item).strip()
        if not value:
            continue
        compacted.append(_truncate_text(value, max_chars=max_chars))
        if len(compacted) >= max_items:
            break
    return compacted


def _build_insufficient_info_note(
    *,
    summary: str,
    required_inputs: list[str],
    clarifying_questions: list[str],
) -> dict[str, Any]:
    """정보 부족 안내를 UI custom element에 전달할 구조화 note로 만든다."""
    return {
        "summary": _truncate_text(summary or "실행에 필요한 정보가 부족합니다.", max_chars=120),
        "required_inputs": _compact_items(required_inputs, max_items=3, max_chars=72),
        "clarifying_questions": _compact_items(clarifying_questions, max_items=2, max_chars=72),
    }


def _build_insufficient_info_preview(plan_note: dict[str, Any] | None) -> str:
    """구형 클라이언트 호환용 정보 부족 미리보기 문자열을 생성한다."""
    if not plan_note:
        return "실행에 필요한 정보가 부족합니다."
    required_inputs = [str(item).strip() for item in list(plan_note.get("required_inputs") or []) if str(item).strip()]
    if required_inputs:
        return "아래 내용을 참고하여 추가 정보를 입력하면 바로 진행할 수 있습니다."
    return "실행에 필요한 정보가 부족합니다. 필요한 정보를 보완해 주세요."


def _route_display_name(route: str) -> str:
    """내부 route 식별자를 사용자 친화적인 표시명으로 변환한다."""
    return {
        "sqldb_agent": "쿼리 실행 및 데이터 조회",
        "query_agent": "쿼리 조회",
        "in_house_model_agent": "사내 모델 실행",
        "report_agent": "보고서 작성",
        "files_agent": "파일 처리",
        "export_agent": "내보내기",
        "viz_agent": "시각화",
    }.get(route, route or "-")


def _format_source_segment_indexes(indexes: list[Any]) -> str:
    """요구사항 세그먼트 인덱스를 사용자용 표기로 정규화한다."""
    values = [str(item).strip() for item in indexes if str(item).strip()]
    if not values:
        return "없음"
    return ", ".join(f"요청 {value}" for value in values)


def _build_plan_preview_from_plan(plan: list[dict[str, Any]]) -> str:
    """HITL UI용 실행 계획을 사용자 친화적인 문장으로 생성한다."""
    if not plan:
        return ""
    lines: list[str] = []
    for index, step in enumerate(plan, start=1):
        route = str(step.get("route", "")).strip()
        lines.append(f"{index}단계. {_route_display_name(route)}")
        lines.append(f"- 목표: {str(step.get('objective', '')).strip() or '-'}")
        lines.append(f"- 기대 결과: {str(step.get('expected_output', '')).strip() or '-'}")
        lines.append(f"- 필요한 데이터: {_format_list(list(step.get('required_data', [])))}")
        if index < len(plan):
            lines.append("")
    return "\n".join(lines).strip()


def _build_plan_preview(state: GraphState) -> str:
    """현재 planner.plan을 HITL 미리보기 문자열로 변환한다."""
    planner_state = get_planner_state(state)
    return _build_plan_preview_from_plan(planner_state["plan"])


def _build_insufficient_info_note_from_state(state: GraphState) -> dict[str, Any]:
    """정보 부족 상태에서 사용자에게 보여줄 note payload를 생성한다."""
    planner_state = get_planner_state(state)
    payload = _parse_analysis_plan_payload(planner_state)

    data_readiness = (
        str(payload.get("data_readiness", "")).strip() or str(planner_state.get("data_readiness", "")).strip()
    )
    missing_information_raw = payload.get("missing_information")
    clarifying_questions_raw = payload.get("clarifying_questions")

    missing_information = (
        [str(item).strip() for item in missing_information_raw if str(item).strip()]
        if isinstance(missing_information_raw, list)
        else []
    )
    clarifying_questions = (
        [str(item).strip() for item in clarifying_questions_raw if str(item).strip()]
        if isinstance(clarifying_questions_raw, list)
        else []
    )

    return _build_insufficient_info_note(
        summary=data_readiness or "현재 요청만으로는 차트 실행 조건을 확정할 수 없습니다.",
        required_inputs=missing_information,
        clarifying_questions=clarifying_questions,
    )


def _normalize_hitl_decision(raw_decision: Any) -> tuple[str, str, str]:
    """Resume payload에서 decision/edit_instruction/request_id를 안전하게 정규화한다."""
    if not isinstance(raw_decision, dict):
        return "reject", "", ""

    decision = str(raw_decision.get("decision", "")).strip().lower()
    if decision not in RESUME_ALLOWED_DECISIONS:
        decision = "reject"
    edit_instruction = str(raw_decision.get("edit_instruction", "")).strip()
    request_id = str(raw_decision.get("request_id", "")).strip()
    return decision, edit_instruction, request_id


def _build_interpreter_output_model(allowed_branches: list[PlannerBranch]) -> type[BaseModel]:
    """edit_instruction 해석 결과를 planner 계약으로 강제하는 structured output 모델을 생성한다."""
    allowed_route_enum = Enum(
        "AllowedPlannerBranchForPatch",
        {route: route for route in allowed_branches},
        type=str,
    )
    step_model = create_model(
        "PlannerPatchStepOutput",
        route=(allowed_route_enum, ...),
        source_segment_indexes=(list[int], Field(default_factory=list)),
        exclusion_filters=(list[str], Field(default_factory=list)),
        rationale=(str, ...),
        objective=(str, ...),
        required_data=(list[str], Field(default_factory=list)),
        expected_output=(str, ...),
    )
    return create_model(
        "PlannerPatchOutput",
        sufficient_info=(bool, ...),
        analysis_goal=(str, ...),
        data_readiness=(str, ...),
        missing_information=(list[str], Field(default_factory=list)),
        clarifying_questions=(list[str], Field(default_factory=list)),
        plan=(list[step_model], Field(default_factory=list)),
    )


def _build_interpreter_messages(
    state: GraphState,
    *,
    interpreter_prompt: str,
    allowed_branches: list[PlannerBranch],
    edit_instruction: str,
) -> list[SystemMessage | HumanMessage]:
    """자연어 edit_instruction을 structured patch로 변환하기 위한 입력을 구성한다."""
    planner_state = get_planner_state(state)
    planner_state_json = json.dumps(planner_state, ensure_ascii=False)
    requirement_segments = list(state.get("requirement_segments") or [])
    segment_lines: list[str] = []
    for index, segment in enumerate(requirement_segments, start=1):
        negatives = ", ".join(segment.get("negatives", [])) or "-"
        segment_lines.append(f"{index}. text={segment.get('text', '')} | negatives={negatives}")
    payload_lines = [
        f"Allowed routes: {'|'.join(allowed_branches)}",
        "",
        "Current planner state:",
        f"- sufficient_info={planner_state.get('sufficient_info')}",
        f"- data_readiness={planner_state.get('data_readiness', '')}",
        f"- current_step_index={planner_state.get('current_step_index', 0)}",
        f"- existing_plan_preview=\n{_build_plan_preview(state) or '-'}",
        f"- planner_state_json={planner_state_json}",
        "",
        "Segmented requirements:",
        "\n".join(segment_lines) if segment_lines else "-",
        "",
        "User edit instruction:",
        edit_instruction or "-",
        "",
        "Return planner patch in the exact structured schema.",
    ]

    options_text = build_planner_available_options_text(allowed_branches)
    prompt = interpreter_prompt.format(
        route_options="|".join(allowed_branches),
        options=options_text,
    )
    return [
        SystemMessage(content=prompt),
        HumanMessage(content="\n".join(payload_lines)),
    ]


def _normalize_interpreter_patch(parsed_result: BaseModel) -> _InterpreterPatch:
    """LLM structured output을 planner state patch로 정규화한다."""
    plan = []
    for step in parsed_result.plan:
        plan.append(
            {
                "route": str(step.route.value),
                "source_segment_indexes": list(step.source_segment_indexes),
                "exclusion_filters": list(step.exclusion_filters),
                "rationale": str(step.rationale).strip(),
                "objective": str(step.objective).strip(),
                "required_data": list(step.required_data),
                "expected_output": str(step.expected_output).strip(),
            }
        )

    sufficient_info = bool(parsed_result.sufficient_info)
    if sufficient_info and not plan:
        sufficient_info = False

    return _InterpreterPatch(
        sufficient_info=sufficient_info,
        analysis_goal=str(parsed_result.analysis_goal).strip(),
        data_readiness=str(parsed_result.data_readiness).strip(),
        missing_information=[
            str(item).strip() for item in list(parsed_result.missing_information) if str(item).strip()
        ],
        clarifying_questions=[
            str(item).strip() for item in list(parsed_result.clarifying_questions) if str(item).strip()
        ],
        plan=plan if sufficient_info else [],
    )


def _build_analysis_plan_from_patch(patch: _InterpreterPatch) -> str:
    """해석된 patch를 planner.analysis_plan(JSON 문자열) 형식으로 직렬화한다."""
    payload = {
        "sufficient_info": bool(patch.sufficient_info),
        "analysis_goal": patch.analysis_goal,
        "data_readiness": patch.data_readiness,
        "missing_information": list(patch.missing_information),
        "clarifying_questions": list(patch.clarifying_questions),
        "plan": list(patch.plan if patch.sufficient_info else []),
    }
    return json.dumps(payload, ensure_ascii=False)


def _build_edit_retry_question(patch: _InterpreterPatch, *, reason: str = "") -> str:
    """Edit patch가 실행 불가일 때 사용자에게 재보완을 요청하는 질문을 생성한다."""
    _ = patch, reason
    return "수정 요청을 반영했지만 아직 실행 가능한 계획이 아닙니다. 아래 항목만 보완해 주세요."


def _build_patch_feedback_note(patch: _InterpreterPatch) -> dict[str, Any]:
    """재보완 요청 시 현재 patch 해석 결과를 구조화 note로 생성한다."""
    summary = patch.data_readiness or patch.analysis_goal or "추가 보완이 필요합니다."
    return _build_insufficient_info_note(
        summary=summary,
        required_inputs=list(patch.missing_information),
        clarifying_questions=list(patch.clarifying_questions),
    )


def _build_insufficient_approve_question(plan_preview: str) -> str:
    """정보 부족 상태에서 approve가 들어오면 edit 유도로 전환하는 질문을 생성한다."""
    lines = [
        "현재 상태로는 승인으로 진행할 수 없습니다.",
        "아래 핵심 정보만 보완해 수정(edit)으로 다시 요청해 주세요.",
    ]
    if plan_preview:
        lines.extend(["", plan_preview])
    return "\n".join(lines).strip()


def plan_approval_gate_node(llm_config: LLMConfig):
    """Planner 결과에 대한 HITL 승인 게이트 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    interpreter_prompt = read_prompt_text(
        "nodes.plan_approval_gate_edit_interpreter",
        default_rel_path="prompts/nodes/plan_approval_gate_edit_interpreter_system.md",
    )
    if not interpreter_prompt:
        raise ValueError("Missing prompt: nodes.plan_approval_gate_edit_interpreter")

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()
        planner_state = get_planner_state(state)
        request_id = str((state.get("hitl") or {}).get("request_id") or uuid.uuid4())
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        pending_planner_update: dict[str, Any] = {}
        plan_note: dict[str, Any] | None = None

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
            plan_preview = _build_plan_preview(state)
            question = "아래 분석 계획으로 진행할까요?"
            if not _is_executable_plan(planner_state):
                question = "현재 정보가 부족합니다."
                plan_note = _build_insufficient_info_note_from_state(state)
                plan_preview = _build_insufficient_info_preview(plan_note)

            if not bool(state.get("allow_hitl", True)):
                can_execute = _is_executable_plan(planner_state)
                final_response = ""
                response_status = "approved" if can_execute else "rejected"
                if not can_execute:
                    final_response = _build_insufficient_approve_question(plan_preview)
                response_payload = {
                    "hitl": {
                        "stage": "planner",
                        "status": response_status,
                        "request_id": request_id,
                        "allowed_decisions": UI_ALLOWED_DECISIONS,
                        "decision": "approve" if can_execute else "reject",
                        "edit_instruction": "",
                        "question": question,
                        "plan_preview": plan_preview,
                        "plan_note": {} if can_execute else plan_note,
                    },
                    **({"routing": {"post_history_destination": "planner_followup"}} if not can_execute else {}),
                    **(
                        {
                            "final_response": final_response,
                            "messages": [AIMessage(content=final_response)],
                        }
                        if final_response
                        else {}
                    ),
                    "run_total_tokens": run_total_tokens,
                }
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
                    model=llm_config.model,
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                    run_total_tokens=run_total_tokens,
                    **build_agent_response_log_kwargs(response_payload),
                )
                return response_payload

            while True:
                raw_decision = interrupt(
                    {
                        "type": "plan_approval",
                        "stage": "planner",
                        "request_id": request_id,
                        "question": question,
                        "allowed_decisions": UI_ALLOWED_DECISIONS,
                        "plan_preview": plan_preview,
                        "plan_note": plan_note or {},
                    }
                )
                decision, edit_instruction, resumed_request_id = _normalize_hitl_decision(raw_decision)
                if resumed_request_id:
                    request_id = resumed_request_id

                if decision == "approve":
                    if not _is_executable_plan(planner_state):
                        question = _build_insufficient_approve_question(plan_preview)
                        if plan_note is None:
                            plan_note = _build_insufficient_info_note_from_state(
                                {
                                    **state,
                                    "planner": planner_state,
                                }
                            )
                        plan_preview = _build_insufficient_info_preview(plan_note)
                        continue
                    response_payload = {
                        "hitl": {
                            "stage": "planner",
                            "status": "approved",
                            "request_id": request_id,
                            "allowed_decisions": UI_ALLOWED_DECISIONS,
                            "decision": decision,
                            "edit_instruction": edit_instruction,
                            "question": question,
                            "plan_preview": plan_preview,
                            "plan_note": {},
                        },
                        **pending_planner_update,
                        "run_total_tokens": run_total_tokens,
                    }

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
                        model=llm_config.model,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=total_tokens,
                        run_total_tokens=run_total_tokens,
                        **build_agent_response_log_kwargs(response_payload),
                    )
                    return response_payload

                if decision == "reject":
                    response_payload = {
                        "hitl": {
                            "stage": "planner",
                            "status": "rejected",
                            "request_id": request_id,
                            "allowed_decisions": UI_ALLOWED_DECISIONS,
                            "decision": decision,
                            "edit_instruction": edit_instruction,
                            "question": question,
                            "plan_preview": plan_preview,
                            "plan_note": {},
                        },
                        "routing": {
                            "post_history_destination": "hitl_rejected",
                        },
                        "final_response": REJECT_FINAL_MESSAGE,
                        "messages": [AIMessage(content=REJECT_FINAL_MESSAGE)],
                        "run_total_tokens": run_total_tokens,
                    }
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
                        model=llm_config.model,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=total_tokens,
                        run_total_tokens=run_total_tokens,
                        **build_agent_response_log_kwargs(response_payload),
                    )
                    return response_payload

                if not edit_instruction:
                    question = "수정 요청 내용을 찾지 못했습니다. 실행에 필요한 정보를 구체적으로 입력해 주세요."
                    continue

                allowed_branches = get_allowed_planner_branches(department_id)
                interpreter_output_model = _build_interpreter_output_model(allowed_branches)
                structured_llm = llm.with_structured_output(interpreter_output_model, include_raw=True)
                interpreter_messages = _build_interpreter_messages(
                    {
                        **state,
                        "planner": planner_state,
                    },
                    interpreter_prompt=interpreter_prompt,
                    allowed_branches=allowed_branches,
                    edit_instruction=edit_instruction,
                )
                try:
                    interpreter_result = await structured_llm.ainvoke(interpreter_messages)
                    parsed_result = interpreter_result["parsed"]
                    raw_result = interpreter_result["raw"]
                    parsing_error = interpreter_result.get("parsing_error")
                    if parsing_error is not None:
                        raise parsing_error
                except Exception:
                    question = (
                        "수정 요청을 plan 형태로 해석하지 못했습니다. "
                        "테이블/조건/기간/원하는 출력을 구체적으로 다시 입력해 주세요."
                    )
                    plan_note = _build_insufficient_info_note_from_state(
                        {
                            **state,
                            "planner": planner_state,
                        }
                    )
                    plan_preview = _build_insufficient_info_preview(plan_note)
                    continue

                prompt_tokens, completion_tokens, total_tokens = extract_usage(raw_result)
                run_total_tokens += total_tokens
                patch = _normalize_interpreter_patch(parsed_result)

                if patch.sufficient_info and patch.plan:
                    pending_planner_update = {
                        "planner": {
                            "analysis_plan": _build_analysis_plan_from_patch(patch),
                            "plan": patch.plan,
                            "sufficient_info": True,
                            "data_readiness": patch.data_readiness or "ready_after_hitl_edit",
                            "followup_message": "",
                            "current_step_index": 0,
                        }
                    }
                    planner_state = {
                        **planner_state,
                        "analysis_plan": _build_analysis_plan_from_patch(patch),
                        "plan": patch.plan,
                        "sufficient_info": True,
                        "data_readiness": patch.data_readiness or "ready_after_hitl_edit",
                        "followup_message": "",
                        "current_step_index": 0,
                    }
                    plan_preview = _build_plan_preview_from_plan(patch.plan)
                    question = "수정된 계획입니다. 이 계획으로 진행할까요?"
                    plan_note = None
                    continue

                question = _build_edit_retry_question(
                    patch,
                    reason="수정 내용이 아직 실행 가능한 planner plan으로 확정되지 않았습니다.",
                )
                plan_note = _build_patch_feedback_note(patch)
                plan_preview = _build_insufficient_info_preview(plan_note)
        except GraphInterrupt:
            # Expected control-flow signal while waiting for HITL decision.
            raise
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
