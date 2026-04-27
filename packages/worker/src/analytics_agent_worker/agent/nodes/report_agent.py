# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/report_agent.py
# 목적: report_agent 응답을 생성하는 LangGraph 노드다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import (
    build_branch_execution_context_messages,
    build_planner_step_input_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    get_request_context,
    upsert_current_execution_step_output,
)

NODE_NAME = "analysis.report_agent"


def report_agent_node(llm_config: LLMConfig):
    """report_agent 노드를 생성한다.

    전달받은 LLM 설정과 시스템 프롬프트를 캡처한 LangGraph 노드 함수를 반환한다.
    """
    llm = create_chat_llm(llm_config)

    node_system_prompt = read_prompt_text("nodes.report_agent")

    async def node(state: GraphState) -> dict[str, Any]:
        """그래프 상태를 받아 LLM을 호출하고 결과 메시지를 다음 상태로 반환한다."""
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
            input_messages = build_planner_step_input_messages(state, node_system_prompt)
            input_messages.extend(build_branch_execution_context_messages(state))
            result = await llm.ainvoke(input_messages)
            prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
            run_total_tokens += total_tokens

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

            # add_messages가 알아서 누적
            content = str(getattr(result, "content", ""))
            return {
                "messages": [result],
                "execution": {
                    "latest_step_index": int((state.get("planner") or {}).get("current_step_index", -1)),
                    "step_outputs": upsert_current_execution_step_output(
                        state,
                        text_output=content,
                        artifacts=build_route_artifacts_for_step(
                            route="report_agent",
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
