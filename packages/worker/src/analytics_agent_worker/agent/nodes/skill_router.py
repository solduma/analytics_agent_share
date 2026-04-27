# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/skill_router.py
# 목적: planner가 만든 실행 계획에서 현재 step을 꺼내 다음 skill branch로 연결한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event

from analytics_agent_worker.agent.graph_state import GraphState, PlannerPlanStep
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_planner_state, get_request_context

NODE_NAME = "analysis.skill_router_agent"


def _to_skill_route(planner_route: str) -> str:
    """권한 체크가 필요한 route만 skill_route 계약으로 변환한다."""
    return {
        "sqldb_agent": "sql_agent",
        "query_agent": "query_agent",
        "in_house_model_agent": "in_house_model_agent",
    }.get(planner_route, "")


def _get_current_plan_step(state: GraphState) -> PlannerPlanStep | None:
    """현재 plan index가 가리키는 planner step을 반환한다."""
    planner_state = get_planner_state(state)
    plan = planner_state["plan"]
    if not isinstance(plan, list) or not plan:
        return None

    current_plan_index = int(planner_state["current_step_index"])
    if current_plan_index < 0 or current_plan_index >= len(plan):
        return None

    step = plan[current_plan_index]
    return step if isinstance(step, dict) else None


def skill_router_agent_node():
    """Planner가 정한 현재 실행 step을 routing 상태로 노출한다."""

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
            current_step = _get_current_plan_step(state)
            if current_step is None:
                raise ValueError("planner.plan is empty or planner.current_step_index is out of range")

            duration_ms = int((time.perf_counter() - started_at) * 1000)
            route = str(current_step["route"])
            rationale = str(current_step.get("rationale", "")).strip()
            skill_route = _to_skill_route(route)
            response_payload = {
                "routing": {
                    "selected_branch": route,
                    "skill_route": skill_route,
                    "rationale": rationale,
                },
                "run_total_tokens": run_total_tokens,
            }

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
