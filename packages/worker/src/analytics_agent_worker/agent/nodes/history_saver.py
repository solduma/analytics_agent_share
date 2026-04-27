# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/history_saver.py
# 목적: 현재 턴의 사용자/assistant 메시지를 Chainlit 저장소에 저장한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.chainlit_store import append_thread_turn_messages
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs, log_node_error, log_node_start
from analytics_agent_worker.tools.state_accessors import (
    get_display_response_text,
    get_execution_state,
    get_request_context,
)

NODE_NAME = "analysis.history_saver"


def _normalize_query_item(raw_item: Any) -> dict[str, Any] | None:
    """query/sql_query artifact item을 QuerySQL element payload 스키마로 정규화한다."""
    if not isinstance(raw_item, dict):
        return None

    normalized_item = dict(raw_item)
    query_sql_markdown = str(normalized_item.get("query_sql_markdown") or "").strip()
    if not query_sql_markdown:
        query_sql = str(normalized_item.get("query_sql") or normalized_item.get("sql") or "").strip()
        if query_sql:
            query_sql_markdown = f"```sql\n{query_sql}\n```"
            normalized_item["query_sql_markdown"] = query_sql_markdown
    if not query_sql_markdown:
        return None
    return normalized_item


def _extract_latest_query_items(state: GraphState) -> list[dict[str, Any]]:
    """execution.step_outputs 중 가장 최근 query artifact 묶음을 반환한다."""
    step_outputs = list(get_execution_state(state).get("step_outputs") or [])
    seen_query_markdown: set[str] = set()

    for step_output in reversed(step_outputs):
        if not isinstance(step_output, dict):
            continue
        artifacts = step_output.get("artifacts") or {}
        if not isinstance(artifacts, dict):
            continue

        raw_items = list(artifacts.get("query") or [])
        raw_items.extend(list(artifacts.get("sql_query") or []))
        normalized_items: list[dict[str, Any]] = []
        for raw_item in raw_items:
            normalized_item = _normalize_query_item(raw_item)
            if normalized_item is None:
                continue
            query_sql_markdown = str(normalized_item.get("query_sql_markdown") or "").strip()
            if query_sql_markdown in seen_query_markdown:
                continue
            seen_query_markdown.add(query_sql_markdown)
            normalized_items.append(normalized_item)
        if normalized_items:
            return normalized_items

    return []


def _build_query_summary_line(query_items: list[dict[str, Any]]) -> str:
    """Query artifact에 포함된 summary_line을 반환한다."""
    if not query_items:
        return ""

    for item in query_items:
        summary_line = str(item.get("query_summary_line") or "").strip()
        if summary_line:
            return summary_line
    return ""


def history_saver_node(llm_config: LLMConfig):
    """현재 턴 메시지를 저장하고 응답 상태는 패스스루한다."""
    _ = llm_config

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()

        log_node_start(
            user_id=user_id,
            department_id=department_id,
            run_id=run_id,
            thread_id=thread_id,
            node=NODE_NAME,
        )

        try:
            assistant_message = get_display_response_text(state)
            query_items = _extract_latest_query_items(state)
            query_summary_line = _build_query_summary_line(query_items)
            suggested_questions = [
                str(question).strip()
                for question in list(state.get("suggested_questions") or [])
                if str(question).strip()
            ][:3]
            response_payload = {
                "display_response": str(state.get("display_response") or "").strip(),
                "final_response": str(state.get("final_response") or "").strip(),
                "suggested_questions": suggested_questions,
                "run_total_tokens": run_total_tokens,
            }

            log_agent_event(
                level="DEBUG",
                event="history_saver_final_response_resolved",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="ok",
                duration_ms=int((time.perf_counter() - started_at) * 1000),
                assistant_message_length=len(assistant_message),
                query_artifact_count=len(query_items),
                suggested_questions_count=len(suggested_questions),
            )

            if state.get("skip_history_save", False):
                log_agent_event(
                    level="DEBUG",
                    event="node_end",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="ok",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    run_total_tokens=run_total_tokens,
                    suggested_questions_count=len(suggested_questions),
                    **build_agent_response_log_kwargs(response_payload),
                )
                return response_payload

            sanitized_messages = list(state.get("sanitized_messages") or [])

            try:
                log_agent_event(
                    level="DEBUG",
                    event="history_save_start",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="running",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    user_message_length=len(
                        str(getattr(sanitized_messages[0], "content", "")) if sanitized_messages else ""
                    ),
                    assistant_message_length=len(assistant_message),
                    query_artifact_count=len(query_items),
                )
                await append_thread_turn_messages(
                    thread_id,
                    user_id=user_id,
                    user_message=str(getattr(sanitized_messages[0], "content", "")) if sanitized_messages else "",
                    assistant_message=assistant_message,
                    query_summary_line=query_summary_line,
                    query_items=query_items,
                )
                log_agent_event(
                    level="DEBUG",
                    event="history_save_end",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="ok",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    query_artifact_count=len(query_items),
                )
            except Exception as history_error:
                log_agent_event(
                    level="WARNING",
                    event="history_save_failed",
                    user_id=user_id,
                    department_id=department_id,
                    run_id=run_id,
                    thread_id=thread_id,
                    node=NODE_NAME,
                    status="error",
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    error_type=type(history_error).__name__,
                    error=str(history_error),
                )
            log_agent_event(
                level="DEBUG",
                event="node_end",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="ok",
                duration_ms=int((time.perf_counter() - started_at) * 1000),
                run_total_tokens=run_total_tokens,
                suggested_questions_count=len(suggested_questions),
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
