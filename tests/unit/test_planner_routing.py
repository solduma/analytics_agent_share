from analytics_agent_core.state import AgentLLMConfigs, LLMConfig
from analytics_agent_worker.agent.graph import (
    _route_after_auth,
    _route_after_entry_router,
    _route_after_guardrail,
    _route_after_plan_approval,
    _route_after_planner,
    _route_after_reviewer,
    _route_after_skill_router,
    build_graph,
)
from analytics_agent_worker.agent.nodes.auth_check import (
    _build_probe_result,
    _get_requested_skill_route,
)
from analytics_agent_worker.agent.nodes.semantic_extractor_agent import (
    _get_output_schema_text,
    _should_run_semantic_extraction,
)


def test_route_after_skill_router_sends_protected_branches_to_semantic_extractor() -> None:
    assert _route_after_skill_router({"routing": {"selected_branch": "sqldb_agent"}}) == "semantic_extractor"
    assert _route_after_skill_router({"routing": {"selected_branch": "query_agent"}}) == "semantic_extractor"
    assert _route_after_skill_router({"routing": {"selected_branch": "in_house_model_agent"}}) == "semantic_extractor"


def test_route_after_skill_router_sends_direct_branches_straight_to_agent() -> None:
    assert _route_after_skill_router({"routing": {"selected_branch": "report_agent"}}) == "report_agent"
    assert _route_after_skill_router({"routing": {"selected_branch": "files_agent"}}) == "files_agent"
    assert _route_after_skill_router({"routing": {"selected_branch": "export_agent"}}) == "export_agent"
    assert _route_after_skill_router({"routing": {"selected_branch": "viz_agent"}}) == "viz_agent"


def test_route_after_guardrail_goes_to_entry_router_when_not_blocked() -> None:
    assert _route_after_guardrail({"guardrail_action": "proceed", "routing": {}}) == "entry_router_agent"


def test_route_after_guardrail_goes_to_history_saver_when_blocked() -> None:
    assert _route_after_guardrail({"guardrail_action": "interrupt", "routing": {}}) == "history_saver"


def test_route_after_entry_router_respects_entry_route_decision() -> None:
    assert _route_after_entry_router({"routing": {"entry_route": "chat"}}) == "chat_agent"
    assert _route_after_entry_router({"routing": {"entry_route": "analysis"}}) == "requirements_segmenter_agent"
    assert _route_after_entry_router({"routing": {"entry_route": "fallback"}}) == "analysis_scope_fallback"


def test_route_after_auth_only_allows_authorized_selected_branch() -> None:
    assert (
        _route_after_auth(
            {
                "routing": {"auth_status": "authorized", "selected_branch": "sqldb_agent"},
            }
        )
        == "sqldb_agent"
    )
    assert (
        _route_after_auth(
            {
                "routing": {"auth_status": "authorized", "selected_branch": "query_agent"},
            }
        )
        == "query_agent"
    )
    assert (
        _route_after_auth(
            {
                "routing": {"auth_status": "authorized", "selected_branch": "in_house_model_agent"},
            }
        )
        == "in_house_model_agent"
    )
    assert (
        _route_after_auth(
            {
                "routing": {"auth_status": "authorized", "selected_branch": "report_agent"},
            }
        )
        == "history_saver"
    )


def test_route_after_reviewer_sends_retry_exhausted_to_fallback_agent() -> None:
    assert (
        _route_after_reviewer(
            {
                "execution": {
                    "review": {
                        "transition_reason": "review_retry_exhausted",
                    }
                }
            }
        )
        == "fallback_agent"
    )


def test_route_after_plan_approval_routes_only_approved_to_skill_router() -> None:
    assert _route_after_plan_approval({"hitl": {"status": "approved"}}) == "skill_router"
    assert _route_after_plan_approval({"hitl": {"status": "rejected"}}) == "suggested_questions"
    assert _route_after_plan_approval({"hitl": {"status": "edit_requested"}}) == "suggested_questions"
    assert _route_after_plan_approval({"hitl": {"status": "unknown"}}) == "suggested_questions"


def test_route_after_planner_always_goes_to_plan_approval_gate() -> None:
    assert _route_after_planner({"planner": {"sufficient_info": True}}) == "plan_approval_gate"
    assert _route_after_planner({"planner": {"sufficient_info": False}}) == "plan_approval_gate"


def test_graph_routes_termination_paths_through_suggested_questions(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    app = build_graph(
        AgentLLMConfigs(
            default_chat=LLMConfig(model="gpt-4.1-mini"),
            light_chat=LLMConfig(model="gpt-4.1-mini"),
            fallback_chat=LLMConfig(model="gpt-4.1-mini"),
            optional_chat=LLMConfig(model="gpt-4.1-mini"),
        )
    )
    graph = app.get_graph()
    edges = {(edge.source, edge.target) for edge in graph.edges}

    assert ("chat_agent", "suggested_questions") in edges
    assert ("analysis_scope_fallback", "suggested_questions") in edges
    assert ("governance_pii_checker_agent", "suggested_questions") in edges
    assert ("plan_approval_gate", "suggested_questions") in edges
    assert ("suggested_questions", "history_saver") in edges


def test_requested_skill_route_matches_planner_branch_contract() -> None:
    assert _get_requested_skill_route("sqldb_agent") == "sql_agent"
    assert _get_requested_skill_route("query_agent") == "query_agent"
    assert _get_requested_skill_route("in_house_model_agent") == "in_house_model_agent"
    assert _get_requested_skill_route("report_agent") == ""


def test_semantic_extraction_runs_only_for_supported_branches() -> None:
    assert _should_run_semantic_extraction("sqldb_agent") is True
    assert _should_run_semantic_extraction("in_house_model_agent") is True
    assert _should_run_semantic_extraction("query_agent") is True
    assert _should_run_semantic_extraction("report_agent") is False


def test_query_semantic_output_schema_mentions_table_and_column_lists() -> None:
    schema_text = _get_output_schema_text("query_agent")
    assert "query_text" in schema_text
    assert "from_tables" in schema_text
    assert "select_columns" in schema_text


def test_auth_probe_result_marks_sqldb_pass_with_minimum_input() -> None:
    probe = _build_probe_result(
        "sqldb_agent",
        {
            "datasource_type": "jdbc",
            "sql_input_summary": "지난달 지역별 매출 합계 조회",
            "target_entities": ["sales_fact"],
            "metrics": ["매출액"],
        },
    )

    assert probe["check"] is True
    assert probe["deny_reason"] == ""


def test_auth_probe_result_marks_code_denied_without_query_text() -> None:
    probe = _build_probe_result(
        "query_agent",
        {
            "backend_type": "chromadb",
            "task_type": "vector_search",
            "query_text": "",
        },
    )

    assert probe["check"] is False
    assert probe["deny_reason"] == "query 실행에 필요한 최소 입력(query_text)이 부족합니다."


def test_auth_probe_result_marks_query_pass_when_query_text_exists() -> None:
    probe = _build_probe_result(
        "query_agent",
        {
            "backend_type": "unknown",
            "task_type": "vector_search",
            "query_text": "매출 상승 요인",
            "from_tables": ["sales_data"],
            "select_columns": ["customer_id"],
        },
    )

    assert probe["check"] is True
    assert probe["deny_reason"] == ""


def test_auth_probe_result_marks_in_house_pass_with_input_text() -> None:
    probe = _build_probe_result(
        "in_house_model_agent",
        {
            "model_type": "forecasting",
            "task_type": "predict",
            "input_text": "최근 12개월 수요 추세 기반 다음 달 예측",
        },
    )

    assert probe["check"] is True
    assert probe["deny_reason"] == ""
