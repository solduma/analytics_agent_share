# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/chat_agent.py
# 목적: 인사/소개/가능 범위 안내 전용 chat_agent 응답을 생성한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import AIMessage, ToolMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import build_analysis_context_messages, build_input_messages
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.report_tools import make_department_capability_tool
from analytics_agent_worker.tools.state_accessors import get_request_context

NODE_NAME = "analysis.chat_agent"


def chat_agent_node(llm_config: LLMConfig):
    """채팅 안내 전용 chat_agent 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    node_system_prompt = read_prompt_text("nodes.chat_agent")

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()
        department_capability_tool = make_department_capability_tool(department_id)
        active_llm = llm.bind_tools([department_capability_tool])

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
            input_messages = build_input_messages(state, node_system_prompt)
            input_messages.extend(build_analysis_context_messages(state))
            result = await active_llm.ainvoke(input_messages)
            prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
            run_total_tokens += total_tokens

            tool_calls = list(getattr(result, "tool_calls", []) or [])
            if tool_calls:
                tool_messages = []
                for tool_call in tool_calls:
                    if tool_call.get("name") != "get_department_capabilities":
                        continue
                    tool_result = department_capability_tool.invoke({})
                    tool_messages.append(
                        ToolMessage(
                            content=str(tool_result),
                            tool_call_id=str(tool_call.get("id", "")),
                        )
                    )

                if tool_messages:
                    result = await active_llm.ainvoke([*input_messages, result, *tool_messages])
                    next_prompt_tokens, next_completion_tokens, next_total_tokens = extract_usage(result)
                    prompt_tokens += next_prompt_tokens
                    completion_tokens += next_completion_tokens
                    total_tokens += next_total_tokens
                    run_total_tokens += next_total_tokens

            duration_ms = int((time.perf_counter() - started_at) * 1000)
            content = str(getattr(result, "content", "") or "").strip()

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

            return {
                "final_response": content,
                "messages": [AIMessage(content=content)],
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
