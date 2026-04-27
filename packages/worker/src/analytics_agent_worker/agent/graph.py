# 파일 위치: packages/worker/src/analytics_agent_worker/agent/graph.py
# 목적: PRD 아키텍처에 맞는 LangGraph 메인 파이프라인을 구성한다.

from functools import lru_cache
from typing import Any

from analytics_agent_core.state import AgentLLMConfigs
from langgraph.graph import END, START, StateGraph

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.nodes import (
    analysis_scope_fallback_node,
    auth_check_node,
    chat_agent_node,
    entry_router_agent_node,
    export_agent_node,
    fallback_agent_node,
    files_agent_node,
    governance_pii_checker_agent_node,
    history_loader_node,
    history_saver_node,
    in_house_model_agent_node,
    plan_approval_gate_node,
    planner_agent_node,
    preflight_guardrail_node,
    query_agent_node,
    report_agent_node,
    requirements_segmenter_agent_node,
    semantic_extractor_agent_node,
    skill_router_agent_node,
    sqldb_agent_node,
    suggested_questions_node,
    synthesize_reviewer_agent_node,
    viz_agent_node,
)
from analytics_agent_worker.agent.settings import load_agent_llm_configs
from analytics_agent_worker.tools.context_builders import build_analysis_context_summary
from analytics_agent_worker.tools.state_accessors import (
    get_execution_state,
    get_hitl_state,
    get_planner_state,
    get_routing_state,
    mark_execution_step_output_status,
)

MAX_REVIEW_RETRY = 3


def _route_after_guardrail(state: GraphState) -> str:
    routing_state = get_routing_state(state)
    if (
        state.get("guardrail_action") == "interrupt"
        or routing_state.get("post_history_destination") == "guardrail_block"
    ):
        return "history_saver"
    return "entry_router_agent"


def _route_after_entry_router(state: GraphState) -> str:
    routing_state = get_routing_state(state)
    entry_route = str(routing_state.get("entry_route", "")).strip()
    if entry_route == "chat":
        return "chat_agent"
    if entry_route == "analysis":
        return "requirements_segmenter_agent"
    return "analysis_scope_fallback"


def _route_after_planner(state: GraphState) -> str:
    _ = get_planner_state(state)
    return "plan_approval_gate"


def _route_after_plan_approval(state: GraphState) -> str:
    hitl_state = get_hitl_state(state)
    status = str(hitl_state.get("status", "")).strip()
    if status == "approved":
        return "skill_router"
    return "suggested_questions"


def _route_after_skill_router(state: GraphState) -> str:
    routing_state = get_routing_state(state)
    branch = str(routing_state.get("selected_branch", "")).strip()
    if not branch:
        return "history_saver"
    if branch in {"report_agent", "files_agent", "export_agent", "viz_agent"}:
        return branch
    if branch in {"sqldb_agent", "query_agent", "in_house_model_agent"}:
        return "semantic_extractor"
    return "history_saver"


def _route_after_auth(state: GraphState) -> str:
    routing_state = get_routing_state(state)
    if routing_state.get("auth_status") != "authorized":
        return "history_saver"
    branch = str(routing_state.get("selected_branch", "")).strip()
    if branch in {"sqldb_agent", "query_agent", "in_house_model_agent"}:
        return branch
    return "history_saver"


def _route_after_reviewer(state: GraphState) -> str:
    review_state = get_execution_state(state)["review"]
    transition_reason = str(review_state.get("transition_reason", "")).strip()
    if transition_reason == "retry_same_step":
        return "skill_router"
    if transition_reason == "advance_to_next_step":
        return "skill_router"
    if transition_reason == "review_retry_exhausted":
        return "fallback_agent"
    return "governance_pii_checker_agent"


def _preflight_guardrail_wrapper_node(base_node):
    async def node(state: GraphState) -> dict[str, Any]:
        result = await base_node(state)
        if result.get("guardrail_action") != "interrupt":
            return result
        return {
            **result,
            "routing": {"post_history_destination": "guardrail_block"},
        }

    return node


def _synthesize_reviewer_wrapper_node(base_node):
    async def node(state: GraphState) -> dict[str, Any]:
        result = await base_node(state)
        merged_state = {
            **state,
            **result,
        }
        review_state = (result.get("execution") or {}).get("review") or {}
        planner_state = get_planner_state(state)
        plan = planner_state["plan"]
        current_plan_index = int(planner_state["current_step_index"])
        previous_review = get_execution_state(state)["review"]
        review_retry_step_index = previous_review.get("retry_step_index")
        current_retry_count = (
            int(previous_review.get("retry_count", 0)) if review_retry_step_index == current_plan_index else 0
        )

        review_passed = bool(review_state.get("passed", False))
        next_plan_index = current_plan_index
        review_escalation_reason = ""

        if review_passed:
            next_retry_count = 0
            next_plan_index = current_plan_index + 1 if isinstance(plan, list) else current_plan_index
            review_transition_reason = (
                "advance_to_next_step" if isinstance(plan, list) and next_plan_index < len(plan) else "plan_completed"
            )
        else:
            next_retry_count = current_retry_count + 1
            if next_retry_count >= MAX_REVIEW_RETRY:
                review_transition_reason = "review_retry_exhausted"
                review_escalation_reason = (
                    "Synthesize reviewer did not approve the output within "
                    f"{next_retry_count} attempts. Latest reviewer feedback: {review_state.get('feedback', '')}"
                )
            else:
                review_transition_reason = "retry_same_step"

        step_outputs = get_execution_state(merged_state)["step_outputs"]
        if review_passed:
            step_outputs = mark_execution_step_output_status(
                merged_state,
                step_index=current_plan_index,
                status="passed",
            )

        updated_review = {
            **previous_review,
            **review_state,
            "retry_count": next_retry_count,
            "retry_step_index": current_plan_index if not review_passed else next_plan_index,
            "escalation_reason": review_escalation_reason,
            "transition_reason": review_transition_reason,
        }
        analysis_context_summary = build_analysis_context_summary(
            {
                **merged_state,
                "execution": {
                    **get_execution_state(merged_state),
                    "step_outputs": step_outputs,
                    "review": updated_review,
                },
            }
        )

        return {
            **result,
            "execution": {
                "context_summary": analysis_context_summary,
                "step_outputs": step_outputs,
                "latest_step_index": current_plan_index
                if review_passed
                else get_execution_state(merged_state)["latest_step_index"],
                "review": updated_review,
            },
            "planner": {
                "current_step_index": next_plan_index,
            },
        }

    return node


def _governance_wrapper_node(base_node):
    async def node(state: GraphState) -> dict[str, Any]:
        result = await base_node(state)
        governance_state = result.get("governance") or {}
        passed = bool(governance_state.get("passed"))
        return {
            **result,
            "governance": {
                "passed": passed,
                "feedback": str(governance_state.get("feedback", "")),
            },
            "routing": {
                "post_history_destination": "governance_pass" if passed else "governance_fail",
            },
        }

    return node


def build_graph(agent_llm_configs: AgentLLMConfigs, *, checkpointer: Any | None = None):
    """PRD 기준 메인 그래프를 구성한다. 모든 종료 응답은 suggested_questions -> history_saver를 거쳐 END로 연결된다."""
    graph = StateGraph(GraphState)

    preflight_node = _preflight_guardrail_wrapper_node(preflight_guardrail_node())
    reviewer_node = _synthesize_reviewer_wrapper_node(synthesize_reviewer_agent_node(agent_llm_configs.light_chat))
    governance_node = _governance_wrapper_node(governance_pii_checker_agent_node(agent_llm_configs.light_chat))

    graph.add_node("history_loader", history_loader_node())
    graph.add_node("preflight_guardrail", preflight_node)
    graph.add_node("entry_router_agent", entry_router_agent_node(agent_llm_configs.default_chat))
    graph.add_node("chat_agent", chat_agent_node(agent_llm_configs.default_chat))
    graph.add_node("analysis_scope_fallback", analysis_scope_fallback_node())
    graph.add_node(
        "requirements_segmenter_agent",
        requirements_segmenter_agent_node(agent_llm_configs.default_chat),
    )
    graph.add_node("planner_agent", planner_agent_node(agent_llm_configs.default_chat))
    graph.add_node("plan_approval_gate", plan_approval_gate_node(agent_llm_configs.default_chat))
    graph.add_node("skill_router", skill_router_agent_node())
    graph.add_node(
        "semantic_extractor",
        semantic_extractor_agent_node(agent_llm_configs.default_chat),
    )
    graph.add_node("auth_check", auth_check_node())
    graph.add_node("report_agent", report_agent_node(agent_llm_configs.default_chat))
    graph.add_node(
        "files_agent",
        files_agent_node(agent_llm_configs.default_chat),
    )
    graph.add_node(
        "export_agent",
        export_agent_node(agent_llm_configs.default_chat),
    )
    graph.add_node("viz_agent", viz_agent_node(agent_llm_configs.default_chat))
    graph.add_node("query_agent", query_agent_node(agent_llm_configs.default_chat))
    graph.add_node("sqldb_agent", sqldb_agent_node(agent_llm_configs.default_chat))
    graph.add_node(
        "in_house_model_agent",
        in_house_model_agent_node(agent_llm_configs.default_chat),
    )
    graph.add_node(
        "synthesize_reviewer",
        reviewer_node,
    )
    graph.add_node("fallback_agent", fallback_agent_node(agent_llm_configs.fallback_chat))
    graph.add_node(
        "governance_pii_checker_agent",
        governance_node,
    )
    graph.add_node("suggested_questions", suggested_questions_node(agent_llm_configs.light_chat))
    graph.add_node("history_saver", history_saver_node(agent_llm_configs.light_chat))

    graph.add_edge(START, "history_loader")
    graph.add_edge("history_loader", "preflight_guardrail")
    graph.add_conditional_edges(
        "preflight_guardrail",
        _route_after_guardrail,
        {
            "entry_router_agent": "entry_router_agent",
            "history_saver": "suggested_questions",
        },
    )
    graph.add_conditional_edges(
        "entry_router_agent",
        _route_after_entry_router,
        {
            "chat_agent": "chat_agent",
            "requirements_segmenter_agent": "requirements_segmenter_agent",
            "analysis_scope_fallback": "analysis_scope_fallback",
        },
    )
    graph.add_edge("requirements_segmenter_agent", "planner_agent")
    graph.add_conditional_edges(
        "planner_agent",
        _route_after_planner,
        {
            "plan_approval_gate": "plan_approval_gate",
        },
    )
    graph.add_conditional_edges(
        "plan_approval_gate",
        _route_after_plan_approval,
        {
            "skill_router": "skill_router",
            "suggested_questions": "suggested_questions",
        },
    )
    graph.add_conditional_edges(
        "skill_router",
        _route_after_skill_router,
        {
            "report_agent": "report_agent",
            "files_agent": "files_agent",
            "export_agent": "export_agent",
            "viz_agent": "viz_agent",
            "semantic_extractor": "semantic_extractor",
        },
    )
    graph.add_edge("semantic_extractor", "auth_check")
    graph.add_conditional_edges(
        "auth_check",
        _route_after_auth,
        {
            "history_saver": "suggested_questions",
            "sqldb_agent": "sqldb_agent",
            "query_agent": "query_agent",
            "in_house_model_agent": "in_house_model_agent",
        },
    )
    graph.add_edge("report_agent", "synthesize_reviewer")
    graph.add_edge("files_agent", "synthesize_reviewer")
    graph.add_edge("export_agent", "synthesize_reviewer")
    graph.add_edge("viz_agent", "synthesize_reviewer")
    graph.add_edge("sqldb_agent", "synthesize_reviewer")
    graph.add_edge("query_agent", "synthesize_reviewer")
    graph.add_edge("in_house_model_agent", "synthesize_reviewer")
    graph.add_edge("chat_agent", "suggested_questions")
    graph.add_edge("analysis_scope_fallback", "suggested_questions")
    graph.add_conditional_edges(
        "synthesize_reviewer",
        _route_after_reviewer,
        {
            "skill_router": "skill_router",
            "fallback_agent": "fallback_agent",
            "governance_pii_checker_agent": "governance_pii_checker_agent",
        },
    )
    graph.add_edge("fallback_agent", "governance_pii_checker_agent")
    graph.add_edge("governance_pii_checker_agent", "suggested_questions")
    graph.add_edge("suggested_questions", "history_saver")
    graph.add_edge("history_saver", END)

    if checkpointer is None:
        return graph.compile()
    return graph.compile(checkpointer=checkpointer)


@lru_cache(maxsize=1)
def get_graph():
    """기본 worker 설정으로 컴파일한 LangGraph 앱을 1회 생성해 재사용한다."""
    return build_graph(load_agent_llm_configs())
