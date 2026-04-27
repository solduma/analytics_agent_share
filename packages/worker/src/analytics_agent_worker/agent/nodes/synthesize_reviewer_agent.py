# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/synthesize_reviewer_agent.py
# 목적: synthesize reviewer agent 노드를 독립 모듈로 제공한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import SystemMessage
from pydantic import BaseModel

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import (
    build_final_synthesis_context_messages,
    build_synthesis_review_context_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import (
    get_current_execution_step_output,
    get_planner_state,
    get_request_context,
    get_viz_anchor_execution_step_output,
)

NODE_NAME = "analysis.synthesize_reviewer_agent"


class ReviewerOutput(BaseModel):
    sufficient: bool
    feedback: str


def _is_last_planner_step(state: GraphState) -> bool:
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    current_step_index = int(planner_state["current_step_index"])
    return isinstance(plan, list) and current_step_index == len(plan) - 1


def _should_skip_review_for_viz_chart_output(state: GraphState) -> bool:
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    current_step_index = int(planner_state["current_step_index"])
    if not isinstance(plan, list) or current_step_index < 0 or current_step_index >= len(plan):
        return False

    current_step = plan[current_step_index]
    if not isinstance(current_step, dict):
        return False
    if str(current_step.get("route", "")).strip() != "viz_agent":
        return False

    current_step_output = get_current_execution_step_output(state)
    if current_step_output is None:
        return False
    artifacts = current_step_output.get("artifacts") or {}
    chartjs_artifacts = list((artifacts or {}).get("chartjs") or [])
    return len(chartjs_artifacts) > 0


def _build_viz_passthrough_feedback() -> str:
    return (
        "viz_agent가 Chart.js artifact를 생성했으므로 reviewer LLM 검증을 생략하고 "
        "해당 응답/차트 구성을 그대로 다음 단계로 전달합니다."
    )


def _should_skip_review_for_query_sql_output(state: GraphState) -> bool:
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    current_step_index = int(planner_state["current_step_index"])
    if not isinstance(plan, list) or current_step_index < 0 or current_step_index >= len(plan):
        return False

    current_step = plan[current_step_index]
    if not isinstance(current_step, dict):
        return False
    if str(current_step.get("route", "")).strip() != "query_agent":
        return False

    current_step_output = get_current_execution_step_output(state)
    if current_step_output is None:
        return False
    artifacts = current_step_output.get("artifacts") or {}
    query_artifacts = list((artifacts or {}).get("query") or [])

    for item in query_artifacts:
        if not isinstance(item, dict):
            continue
        query_sql_markdown = str(item.get("query_sql_markdown") or "").strip()
        if query_sql_markdown:
            return True
    return False


def _build_query_passthrough_feedback() -> str:
    return (
        "query_agent가 SQL artifact(query_sql_markdown)를 생성했으므로 reviewer LLM 검증을 생략하고 "
        "해당 응답/SQL 레퍼런스를 그대로 다음 단계로 전달합니다."
    )


def _merge_viz_anchor_with_supplemental_text(viz_anchor_text: str, supplemental_text: str) -> str:
    """Viz 설명 anchor를 그대로 유지하면서 추가 설명만 뒤에 붙인다."""
    anchor = str(viz_anchor_text).strip()
    supplemental = str(supplemental_text).strip()
    if not anchor:
        return supplemental
    if not supplemental:
        return anchor
    if supplemental == anchor:
        return anchor
    if anchor in supplemental:
        return supplemental
    return f"{anchor}\n\n{supplemental}"


def _has_meaningful_text_output(text_output: str) -> bool:
    """텍스트 출력이 비어 있거나 placeholder가 아닌지 검사한다."""
    normalized = str(text_output or "").strip()
    return bool(normalized and normalized != "(empty)")


def synthesize_reviewer_agent_node(llm_config: LLMConfig):
    """누적된 분석 결과를 검토하고 재시도 필요 여부를 판단하는 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    structured_llm = llm.with_structured_output(ReviewerOutput, include_raw=True)
    system_prompt = read_prompt_text("nodes.synthesize_reviewer_agent")
    synthesis_system_prompt = read_prompt_text(
        "nodes.synthesize_reviewer_agent_final_synthesis",
        default_rel_path="prompts/nodes/synthesize_reviewer_agent_final_synthesis_system.md",
    )

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()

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
            review_feedback = ""
            review_passed = False
            skip_viz_review = _should_skip_review_for_viz_chart_output(state)
            skip_query_review = _should_skip_review_for_query_sql_output(state)
            if skip_viz_review:
                review_feedback = _build_viz_passthrough_feedback()
                review_passed = True
                prompt_tokens = 0
                completion_tokens = 0
                total_tokens = 0
            elif skip_query_review:
                review_feedback = _build_query_passthrough_feedback()
                review_passed = True
                prompt_tokens = 0
                completion_tokens = 0
                total_tokens = 0
            else:
                input_messages = [SystemMessage(content=system_prompt)]
                input_messages.extend(build_synthesis_review_context_messages(state))
                result = await structured_llm.ainvoke(input_messages)
                parsed = result["parsed"]
                raw_result = result["raw"]
                parsing_error = result.get("parsing_error")
                if parsing_error is not None:
                    raise parsing_error
                prompt_tokens, completion_tokens, total_tokens = extract_usage(raw_result)
                run_total_tokens += total_tokens
                review_feedback = parsed.feedback
                review_passed = bool(parsed.sufficient)

            response: dict[str, Any] = {
                "execution": {
                    "review": {
                        "passed": review_passed,
                        "retry_step_index": int(get_planner_state(state)["current_step_index"]),
                        "feedback": review_feedback,
                        "escalation_reason": "",
                        "transition_reason": "",
                    },
                },
                "run_total_tokens": run_total_tokens,
            }

            if review_passed and _is_last_planner_step(state):
                current_step_output = get_current_execution_step_output(state)
                current_step_text_output = str((current_step_output or {}).get("text_output") or "").strip()

                if _has_meaningful_text_output(current_step_text_output):
                    synthesized_response = current_step_text_output
                else:
                    synthesis_messages = [SystemMessage(content=synthesis_system_prompt)]
                    synthesis_messages.extend(build_final_synthesis_context_messages(state))
                    synthesis_result = await llm.ainvoke(synthesis_messages)
                    synth_prompt_tokens, synth_completion_tokens, synth_total_tokens = extract_usage(synthesis_result)
                    run_total_tokens += synth_total_tokens
                    response["run_total_tokens"] = run_total_tokens
                    prompt_tokens += synth_prompt_tokens
                    completion_tokens += synth_completion_tokens
                    total_tokens += synth_total_tokens
                    synthesized_response = str(getattr(synthesis_result, "content", "")).strip()

                    viz_anchor_output = get_viz_anchor_execution_step_output(state)
                    if viz_anchor_output is not None:
                        synthesized_response = _merge_viz_anchor_with_supplemental_text(
                            viz_anchor_output["text_output"],
                            synthesized_response,
                        )

                if not _has_meaningful_text_output(synthesized_response):
                    synthesized_response = current_step_text_output or "(empty)"

                response["final_response"] = synthesized_response

            duration_ms = int((time.perf_counter() - started_at) * 1000)

            log_kwargs: dict[str, Any] = {
                "level": "DEBUG",
                "event": "node_end",
                "user_id": user_id,
                "department_id": department_id,
                "run_id": run_id,
                "thread_id": thread_id,
                "node": NODE_NAME,
                "status": "ok",
                "duration_ms": duration_ms,
                "run_total_tokens": run_total_tokens,
            }
            if total_tokens > 0:
                log_kwargs.update(
                    {
                        "model": llm_config.model,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": total_tokens,
                    }
                )
            if skip_viz_review:
                log_kwargs["shortcut"] = "viz_chart_passthrough"
            elif skip_query_review:
                log_kwargs["shortcut"] = "query_sql_passthrough"
            log_kwargs.update(
                build_agent_response_log_kwargs({"sufficient": review_passed, "feedback": review_feedback})
            )

            log_agent_event(**log_kwargs)
            return response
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
