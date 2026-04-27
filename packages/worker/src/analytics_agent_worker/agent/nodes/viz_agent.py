# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/viz_agent.py
# 목적: 시각화/리포트형 최종 응답과 Chart.js 아티팩트 생성을 담당하는 LangGraph 노드다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.callbacks import adispatch_custom_event

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.chart_generator import generate_chart_config
from analytics_agent_worker.tools.context_builders import (
    build_branch_execution_context_messages,
    build_current_turn_messages,
    build_planner_step_input_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    get_request_context,
    upsert_current_execution_step_output,
)

NODE_NAME = "analysis.viz_agent"


def viz_agent_node(llm_config: LLMConfig):
    """시각화/리포트형 최종 응답 노드를 생성한다."""
    llm = create_chat_llm(llm_config)
    system_prompt = read_prompt_text("nodes.viz_agent_text_response")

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
            # Call 1: text response — one-liner summary stored in final_response,
            # flushed to the user by the worker when history_saver completes.
            input_messages = build_planner_step_input_messages(state, system_prompt)
            input_messages.extend(build_branch_execution_context_messages(state))
            result = await llm.ainvoke(input_messages)
            prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
            run_total_tokens += total_tokens

            # Call 2: chart config — generate_chart_config() uses the viz_agent_chart_config
            # prompt to produce ChartOutput (charts + filters). Results are saved in the
            # current execution step artifacts and dispatched as custom events so worker.py
            # can buffer and flush them.
            chartjs_artifacts: list[dict] = []
            try:
                conversation_messages = [
                    *list(state.get("history_messages") or []),
                    *build_current_turn_messages(state),
                ]
                chart_output = await generate_chart_config(conversation_messages, llm_config)
                if chart_output and chart_output.should_render:
                    for chart_item in chart_output.charts:
                        artifact = {
                            "title": chart_item.title,
                            "config": chart_item.config,
                            "filtered_by": chart_item.filtered_by,
                        }
                        chartjs_artifacts.append(artifact)
                        await adispatch_custom_event("chartjs_artifact", artifact)
                    for filter_def in chart_output.filters:
                        await adispatch_custom_event(
                            "dashboard_filter_artifact",
                            filter_def.model_dump(exclude_none=True),
                        )
            except Exception as chart_err:
                log_agent_event(
                    level="WARNING",
                    event="chart_generation_failed",
                    user_id=user_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="ok",
                    duration_ms=0,
                    error_type=type(chart_err).__name__,
                    error=str(chart_err),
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
                model=llm_config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                run_total_tokens=run_total_tokens,
                **build_agent_response_log_kwargs(result),
            )

            text_output = str(getattr(result, "content", "")).strip()
            return {
                "messages": [result],
                "execution": {
                    "latest_step_index": int((state.get("planner") or {}).get("current_step_index", -1)),
                    "step_outputs": upsert_current_execution_step_output(
                        state,
                        text_output=text_output,
                        artifacts=build_route_artifacts_for_step(
                            route="viz_agent",
                            chartjs_artifacts=chartjs_artifacts,
                        ),
                    ),
                },
                "run_total_tokens": run_total_tokens,
            }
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
