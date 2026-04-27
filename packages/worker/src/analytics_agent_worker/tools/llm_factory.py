import time
from collections.abc import Callable
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import get_worker_setting_section


def create_chat_llm(llm_config: LLMConfig):
    """공통 LLM 설정을 LangChain Chat 모델 인스턴스로 변환한다."""
    try:
        from langchain_openai import ChatOpenAI
    except ModuleNotFoundError as e:
        raise RuntimeError("langchain-openai is required. Install package 'langchain-openai>=0.2'.") from e

    kwargs = {
        "model": llm_config.model,
        "temperature": llm_config.temperature,
        "max_tokens": llm_config.max_tokens,
        "top_p": llm_config.top_p,
        "frequency_penalty": llm_config.frequency_penalty,
        "presence_penalty": llm_config.presence_penalty,
        "timeout": llm_config.request_timeout,
        "streaming": llm_config.streaming,
    }
    base_url = get_worker_setting_section("lm").get("base_url")
    if base_url:
        kwargs["base_url"] = base_url
    return ChatOpenAI(**kwargs)


def extract_usage(result: Any) -> tuple[int, int, int]:
    """LLM 응답 객체마다 다른 usage 메타데이터를 한 형식으로 정규화한다."""
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0

    usage_metadata = getattr(result, "usage_metadata", None)
    if isinstance(usage_metadata, dict):
        prompt_tokens = int(usage_metadata.get("input_tokens") or 0)
        completion_tokens = int(usage_metadata.get("output_tokens") or 0)
        total_tokens = int(usage_metadata.get("total_tokens") or 0)

    response_metadata = getattr(result, "response_metadata", None)
    if isinstance(response_metadata, dict):
        token_usage = response_metadata.get("token_usage")
        if isinstance(token_usage, dict):
            prompt_tokens = int(token_usage.get("prompt_tokens") or prompt_tokens or 0)
            completion_tokens = int(token_usage.get("completion_tokens") or completion_tokens or 0)
            total_tokens = int(token_usage.get("total_tokens") or total_tokens or 0)

    if total_tokens == 0:
        total_tokens = prompt_tokens + completion_tokens

    return prompt_tokens, completion_tokens, total_tokens


def make_llm_state_node(
    *,
    node_name: str,
    prompt_key: str,
    llm_config: LLMConfig,
    state_builder: Callable[[GraphState, str, int], dict[str, Any]],
):
    """공통 LLM 호출/로깅 패턴을 사용하는 execution 계열 node factory를 만든다."""
    from analytics_agent_worker.agent.settings import read_prompt_text
    from analytics_agent_worker.tools.context_builders import (
        build_branch_execution_context_messages,
        build_planner_step_input_messages,
    )
    from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
    from analytics_agent_worker.tools.state_accessors import get_request_context

    llm = create_chat_llm(llm_config)
    system_prompt = read_prompt_text(prompt_key)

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
            node=node_name,
            status="running",
            duration_ms=0,
        )

        try:
            input_messages = build_planner_step_input_messages(state, system_prompt)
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
                node=node_name,
                status="ok",
                duration_ms=duration_ms,
                model=llm_config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                run_total_tokens=run_total_tokens,
                **build_agent_response_log_kwargs(result),
            )

            return state_builder(state, str(getattr(result, "content", "")), run_total_tokens)
        except Exception as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            log_agent_event(
                level="ERROR",
                event="error",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=node_name,
                status="error",
                duration_ms=duration_ms,
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    return node
