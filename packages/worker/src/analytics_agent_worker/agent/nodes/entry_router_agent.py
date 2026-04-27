# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/entry_router_agent.py
# 목적: preflight 이후 요청을 chat/analysis/fallback 경로로 분기한다.

import time
from typing import Any, Literal

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import build_current_turn_messages
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_request_context

NODE_NAME = "analysis.entry_router_agent"


class EntryRouterOutput(BaseModel):
    """entry 라우팅 결과를 구조화해 반환한다."""

    route: Literal["chat", "analysis", "fallback"] = Field(description="Entry route decision")
    rationale: str = Field(description="Why the route was selected")


def _build_router_messages(state: GraphState, system_prompt: str) -> list[SystemMessage | HumanMessage]:
    """Entry router 입력 메시지를 구성한다."""
    current_messages = build_current_turn_messages(state)
    current_content = ""
    if current_messages:
        current_content = str(getattr(current_messages[-1], "content", "")).strip()

    history_messages = list(state.get("history_messages") or [])
    history_lines: list[str] = []
    for message in history_messages[-4:]:
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            continue
        role = "user" if getattr(message, "type", "") == "human" else "assistant"
        history_lines.append(f"- {role}: {content.strip()}")

    payload_lines = [f'Current request:\n"{current_content}"']
    if history_lines:
        payload_lines.extend(["", "Recent conversation:", *history_lines])

    return [
        SystemMessage(content=system_prompt),
        HumanMessage(content="\n".join(payload_lines)),
    ]


def entry_router_agent_node(llm_config: LLMConfig):
    """요청을 entry route로 분기하는 LLM 라우터 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    structured_llm = llm.with_structured_output(
        EntryRouterOutput,
        include_raw=True,
    )
    system_prompt = read_prompt_text("nodes.entry_router_agent")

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
            input_messages = _build_router_messages(state, system_prompt)
            result = await structured_llm.ainvoke(input_messages)
            parsed_result = result["parsed"]
            raw_result = result["raw"]
            parsing_error = result.get("parsing_error")
            if parsing_error is not None:
                raise parsing_error

            prompt_tokens, completion_tokens, total_tokens = extract_usage(raw_result)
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
                **build_agent_response_log_kwargs(parsed_result),
            )

            return {
                "routing": {
                    "entry_route": parsed_result.route,
                    "rationale": parsed_result.rationale,
                    "selected_branch": "",
                    "skill_route": "",
                    "auth_status": "",
                    "post_history_destination": "",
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
