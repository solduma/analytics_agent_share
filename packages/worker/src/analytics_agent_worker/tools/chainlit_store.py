# 파일 위치: packages/worker/src/analytics_agent_worker/tools/chainlit_store.py
# 목적: Chainlit 대화 이력을 API를 통해 읽고 저장하는 클라이언트 어댑터다.
# SQLite에 직접 접근하지 않고 analytics_agent_api /history 엔드포인트를 호출한다.

import logging
import os
from typing import Any

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from analytics_agent_worker.agent.nodes.preflight_guardrail import (
    sanitize_user_message_for_history,
)
from analytics_agent_worker.agent.settings import get_worker_setting_section

logger = logging.getLogger(__name__)

_HISTORY_TIMEOUT_S = 5.0


def _get_api_base() -> str:
    """Resolve the API base URL from env or worker settings."""
    chainlit_cfg = get_worker_setting_section("chainlit")
    configured = os.getenv("CHAT_API_BASE") or chainlit_cfg.get("chat_api_base", "http://localhost:8000")
    return str(configured).rstrip("/")


def _message_from_role(role: str, content: str) -> BaseMessage:
    if role == "system":
        return SystemMessage(content=content)
    if role == "user":
        return HumanMessage(content=content)
    return AIMessage(content=content)


async def load_thread_history_messages(
    thread_id: str,
    *,
    max_messages: int = 10,
) -> list[BaseMessage]:
    """Fetch the most recent messages for a thread from the history API."""
    if not thread_id or thread_id == "unknown":
        return []

    url = f"{_get_api_base()}/history/thread/{thread_id}/messages"
    try:
        async with httpx.AsyncClient(timeout=_HISTORY_TIMEOUT_S) as client:
            resp = await client.get(url, params={"max_messages": max_messages})
            resp.raise_for_status()
            raw_messages: list[dict[str, str]] = resp.json()
    except Exception:
        logger.warning("Failed to load thread history from API; returning empty history", exc_info=True)
        return []

    messages: list[BaseMessage] = []
    for msg in raw_messages:
        role = str(msg.get("role") or "")
        content = str(msg.get("content") or "")
        if not role or not content:
            continue
        if role == "user":
            # Sanitize before feeding into LLM context — this is a worker-side concern.
            content, _ = sanitize_user_message_for_history(content)
        messages.append(_message_from_role(role, content))
    return messages


async def append_thread_turn_messages(
    thread_id: str,
    *,
    user_id: str,
    user_message: str,
    assistant_message: str,
    query_summary_line: str = "",
    query_items: list[dict[str, Any]] | None = None,
) -> None:
    """Persist one conversation turn to the history API."""
    normalized_query_items = [item for item in list(query_items or []) if isinstance(item, dict)]
    if not thread_id or thread_id == "unknown":
        return
    if not user_message and not assistant_message and not normalized_query_items:
        return

    url = f"{_get_api_base()}/history/thread/{thread_id}/turn"
    payload = {
        "user_id": user_id,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "query_summary_line": str(query_summary_line or "").strip(),
        "query_items": normalized_query_items,
    }
    try:
        async with httpx.AsyncClient(timeout=_HISTORY_TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
    except Exception:
        logger.warning("Failed to save thread turn to API; history may be incomplete", exc_info=True)
