# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/auth_check.py
# 목적: semantic_extraction 기반으로 branch별 실제 API 호출 준비 여부를 최소 스캐폴딩으로 점검한다.

import json
import time
from typing import Any

from langchain_core.messages import AIMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.log_helpers import (
    build_agent_response_log_kwargs,
    log_node_end,
    log_node_error,
    log_node_start,
)
from analytics_agent_worker.tools.state_accessors import get_request_context, get_routing_state

NODE_NAME = "analysis.auth_check"


def _get_selected_branch(state: GraphState) -> str:
    """현재 planner step이 선택한 branch를 반환한다."""
    return str(get_routing_state(state).get("selected_branch", "")).strip()


def _get_requested_skill_route(branch: str) -> str:
    """branch를 권한 체크 대상 skill route로 변환한다."""
    if branch == "sqldb_agent":
        return "sql_agent"
    if branch == "query_agent":
        return "query_agent"
    if branch == "in_house_model_agent":
        return "in_house_model_agent"
    return ""


def _parse_semantic_extraction(state: GraphState) -> dict[str, Any]:
    """semantic_extraction JSON 문자열을 dict로 변환한다."""
    raw = str(state.get("semantic_extraction") or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _probe_sqldb_access(payload: dict[str, Any]) -> dict[str, Any]:
    """Sqldb branch용 최소 API 호출 준비 상태를 점검한다."""
    sql_input_summary = str(payload.get("sql_input_summary") or "").strip()
    target_entities = [str(item).strip() for item in payload.get("target_entities", []) if str(item).strip()]
    metrics = [str(item).strip() for item in payload.get("metrics", []) if str(item).strip()]
    check = bool(sql_input_summary or metrics or target_entities)
    deny_reason = (
        "" if check else "sqldb 실행에 필요한 최소 입력(sql_input_summary/metrics/target_entities)이 부족합니다."
    )
    return {
        "check": check,
        "deny_reason": deny_reason,
    }


def _probe_query_access(payload: dict[str, Any]) -> dict[str, Any]:
    """Query branch용 최소 vector/code API 호출 준비 상태를 점검한다."""
    query_text = str(payload.get("query_text") or "").strip()
    check = bool(query_text)
    deny_reason = "" if check else "query 실행에 필요한 최소 입력(query_text)이 부족합니다."
    return {
        "check": check,
        "deny_reason": deny_reason,
    }


def _probe_in_house_access(payload: dict[str, Any]) -> dict[str, Any]:
    """in_house branch용 최소 내부 모델 API 호출 준비 상태를 점검한다."""
    input_text = str(payload.get("input_text") or "").strip()
    check = bool(input_text)
    deny_reason = "" if check else "in-house 모델 실행에 필요한 최소 입력(input_text)이 부족합니다."
    return {
        "check": check,
        "deny_reason": deny_reason,
    }


def _build_probe_result(branch: str, payload: dict[str, Any]) -> dict[str, Any]:
    """branch별 최소 probe 결과를 반환한다."""
    if branch == "sqldb_agent":
        return _probe_sqldb_access(payload)
    if branch == "query_agent":
        return _probe_query_access(payload)
    if branch == "in_house_model_agent":
        return _probe_in_house_access(payload)
    raise ValueError(f"auth_check received unexpected branch: {branch or '-'}")


def auth_check_node():
    """semantic_extraction 기반으로 branch별 최소 access probe를 수행한다."""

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

        try:
            selected_branch = _get_selected_branch(state)
            requested = _get_requested_skill_route(selected_branch)
            if selected_branch not in {"sqldb_agent", "query_agent", "in_house_model_agent"}:
                raise ValueError(f"auth_check received unexpected branch: {selected_branch or '-'}")

            semantic_payload = _parse_semantic_extraction(state)
            probe = _build_probe_result(selected_branch, semantic_payload)
            check = bool(probe["check"])
            auth_status = "authorized" if check else "denied"
            deny_reason = str(probe["deny_reason"]).strip()
            deny_message = ""
            response_messages: list[AIMessage] = []
            post_history_destination = ""
            if auth_status == "denied":
                deny_message = (
                    f"{selected_branch} 실행에 필요한 최소 호출 사양이 부족합니다. "
                    f"{deny_reason} semantic_extraction을 먼저 보강해 주세요."
                )
                response_messages = [AIMessage(content=deny_message)]
                post_history_destination = "access_deny"

            response = {
                "auth_probe": {
                    "branch": selected_branch,
                    "check": check,
                    "deny_reason": deny_reason,
                },
                "routing": {
                    "selected_branch": selected_branch,
                    "skill_route": requested,
                    "auth_status": auth_status,
                    "post_history_destination": post_history_destination,
                },
            }
            if response_messages:
                response["messages"] = response_messages

            log_node_end(
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                started_at=started_at,
                **build_agent_response_log_kwargs(response),
            )
            return response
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
