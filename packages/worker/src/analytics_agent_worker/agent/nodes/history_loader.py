# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/history_loader.py
# 목적: Chainlit 저장소에서 이전 대화를 불러와 그래프 상태에 합친다.

import time
from typing import Any

from langchain_core.messages import BaseMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.chainlit_store import load_thread_history_messages
from analytics_agent_worker.tools.log_helpers import (
    build_agent_response_log_kwargs,
    log_node_end,
    log_node_error,
    log_node_start,
)
from analytics_agent_worker.tools.state_accessors import get_request_context

NODE_NAME = "analysis.history_loader"


def _should_load_history(messages: list[BaseMessage], thread_id: str) -> bool:
    """히스토리 조회가 필요한 진입 요청인지 판별한다.

    이 노드는 그래프 실행마다 호출되지만, 실제 DB 조회는
    "thread가 있고, 현재 턴이 있으며, 마지막 메시지가 사용자 발화인 경우"에만 수행한다.
    """
    if not thread_id or thread_id == "unknown":
        return False
    if not messages:
        return False
    latest = messages[-1]
    return getattr(latest, "type", "") == "human"


def history_loader_node():
    """이전 대화 히스토리를 불러와 현재 턴과 분리된 상태 필드에 적재한다.

    이 노드는 `messages` 자체를 직접 덮어쓰지 않는다.
    과거 대화는 `history_messages`에 따로 저장해 두고,
    이후 LLM 호출 직전에 `history_messages + current_messages`로 합쳐 사용한다.
    """

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, _ = get_request_context(state)
        started_at = time.perf_counter()

        log_node_start(
            user_id=user_id,
            department_id=department_id,
            run_id=run_id,
            thread_id=thread_id,
            node=NODE_NAME,
        )

        messages = list(state["messages"])
        try:
            # 1) 현재 요청이 히스토리 조회 대상이 아니면 그대로 통과한다.
            if not _should_load_history(messages, thread_id):
                response_payload: dict[str, Any] = {}
                log_node_end(
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    started_at=started_at,
                    **build_agent_response_log_kwargs(response_payload),
                )
                return response_payload

            # 2) thread_id 기준으로 저장된 이전 턴 히스토리를 조회한다.
            db_history_messages = await load_thread_history_messages(thread_id)
            if not db_history_messages:
                # 저장된 히스토리가 없으면 새로 적재할 값 없이 그대로 진행한다.
                response_payload = {}
                log_node_end(
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    started_at=started_at,
                    **build_agent_response_log_kwargs(response_payload),
                )
                return response_payload

            # 3) 현재 턴은 아직 history_saver 이전이라 DB에 없다고 가정하고,
            #    조회한 이전 대화만 `history_messages`로 넘긴다.
            response_payload = {"history_messages": list(db_history_messages)}
            log_node_end(
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                started_at=started_at,
                **build_agent_response_log_kwargs(response_payload),
            )
            return response_payload
        except Exception as e:
            log_node_error(
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                started_at=started_at,
                error=e,
            )
            raise

    return node
