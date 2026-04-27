# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/suggested_questions.py
# 목적: 최종 응답 기반 추천 후속 질문을 생성해 상태에 반영한다.

import asyncio
import time
from contextlib import suppress
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.callbacks.manager import adispatch_custom_event

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_final_response_text, get_request_context
from analytics_agent_worker.tools.suggested_questions import (
    create_suggested_questions_tool,
    invoke_suggested_questions_tool,
    normalize_suggested_questions,
)

NODE_NAME = "analysis.suggested_questions"
SUGGESTED_QUESTIONS_TIMEOUT_S = 5


def suggested_questions_node(llm_config: LLMConfig):
    """최종 응답 기반 추천 후속 질문 생성 노드를 만든다."""
    suggested_questions_tool = create_suggested_questions_tool(llm_config)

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
            final_response = get_final_response_text(state)
            display_response = final_response
            log_agent_event(
                level="DEBUG",
                event="suggested_questions_final_response_resolved",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="ok",
                duration_ms=int((time.perf_counter() - started_at) * 1000),
            )

            try:
                log_agent_event(
                    level="DEBUG",
                    event="suggested_questions_start",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="running",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                )
                suggestion_result = await asyncio.wait_for(
                    invoke_suggested_questions_tool(
                        suggested_questions_tool,
                        final_response=final_response,
                        model=llm_config.model,
                    ),
                    timeout=SUGGESTED_QUESTIONS_TIMEOUT_S,
                )
                log_agent_event(
                    level="DEBUG",
                    event="suggested_questions_end",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="ok",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    suggested_questions_count=len(list(suggestion_result.get("questions") or [])),
                )
            except TimeoutError:
                suggestion_result = {
                    "questions": normalize_suggested_questions([]),
                    "model": llm_config.model,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                }
                log_agent_event(
                    level="WARNING",
                    event="suggested_questions_timeout",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="error",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    timeout_s=SUGGESTED_QUESTIONS_TIMEOUT_S,
                )

            suggested_questions = list(suggestion_result.get("questions") or [])[:3]
            if suggested_questions:
                with suppress(RuntimeError):
                    await adispatch_custom_event(
                        "suggested_questions_artifact",
                        {"questions": suggested_questions},
                    )

            prompt_tokens = int(suggestion_result.get("prompt_tokens") or 0)
            completion_tokens = int(suggestion_result.get("completion_tokens") or 0)
            total_tokens = int(suggestion_result.get("total_tokens") or 0)
            run_total_tokens += total_tokens
            response_payload = {
                "final_response": final_response,
                "display_response": display_response,
                "suggested_questions": suggested_questions,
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
                model=str(suggestion_result.get("model") or llm_config.model),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                run_total_tokens=run_total_tokens,
                suggested_questions_count=len(suggested_questions),
                **build_agent_response_log_kwargs(response_payload),
            )
            return response_payload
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
