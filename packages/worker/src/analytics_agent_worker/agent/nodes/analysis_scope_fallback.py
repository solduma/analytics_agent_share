# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/analysis_scope_fallback.py
# 목적: 분석 범위를 벗어난 요청에 대해 고정 안내 메시지를 반환한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from langchain_core.messages import AIMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_request_context

NODE_NAME = "analysis.analysis_scope_fallback"
FALLBACK_MESSAGE = (
    "현재는 분석 관련 요청만 도와드릴 수 있습니다. 분석 목적이나 데이터 조건을 알려주시면 바로 이어서 도와드리겠습니다."
)


def analysis_scope_fallback_node():
    """분석 범위 밖 요청에 대한 고정 안내 응답 노드를 만든다."""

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
            response_payload = {
                "final_response": FALLBACK_MESSAGE,
                "messages": [AIMessage(content=FALLBACK_MESSAGE)],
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
