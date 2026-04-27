from analytics_agent_worker.tools.context_builders import (
    build_analysis_context_summary,
    build_branch_execution_context_messages,
    build_governance_context_messages,
    build_planner_step_context_messages,
    build_requirement_segment_context_messages,
    build_synthesis_review_context_messages,
)
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    compose_display_response_text,
    get_display_response_text,
    get_final_response_text,
)
from langchain_core.messages import AIMessage


def test_build_planner_step_context_messages_uses_current_planner_step() -> None:
    state = {
        "history_messages": [AIMessage(content="직전 assistant 응답 본문")],
        "requirement_segments": [
            {
                "text": "직전 assistant 응답을 표로 정리해줘",
                "negatives": [],
                "resolved_from_history": True,
                "reference_target": "assistant_response",
                "reference_summary": "assistant 응답 요약",
                "reference_message_indexes": [0],
            }
        ],
        "planner": {
            "plan": [
                {
                    "route": "sqldb_agent",
                    "source_segment_indexes": [1],
                    "exclusion_filters": ["환불 제외"],
                    "rationale": "매출 집계가 필요하다.",
                    "objective": "지난 분기 매출 합계를 계산한다.",
                    "required_data": ["sales_fact.revenue"],
                    "expected_output": "분기 매출 수치와 집계 기준",
                }
            ],
            "current_step_index": 0,
        },
    }

    messages = build_planner_step_context_messages(state)

    assert len(messages) == 1
    content = messages[0].content
    assert "Current planner step:" in content
    assert "route=sqldb_agent" in content
    assert "source_segment_indexes=1" in content
    assert "exclusion_filters=환불 제외" in content
    assert "objective=지난 분기 매출 합계를 계산한다." in content
    assert "required_data=sales_fact.revenue" in content
    assert "expected_output=분기 매출 수치와 집계 기준" in content
    assert "Referenced history inputs:" in content
    assert "직전 assistant 응답 본문" in content


def test_build_branch_execution_context_messages_adds_branch_specific_context() -> None:
    state = {
        "routing": {"selected_branch": "sqldb_agent"},
        "semantic_extraction": '{"branch":"sqldb_agent","sql_input_summary":"지난달 지역별 매출 합계 조회"}',
        "sql_reference_context": "sales_fact(order_date, revenue, region)",
        "auth_probe": {
            "check": True,
            "deny_reason": "",
        },
        "execution": {
            "context_summary": "이전 리뷰에서 SQL 근거를 더 보강하라고 했다.",
            "skill_outputs": {},
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "sqldb_agent",
                    "objective": "집계",
                    "expected_output": "SQL",
                    "text_output": "지난달 매출을 집계했다.",
                    "artifacts": {
                        "sqldb": [{"type": "sql", "content": "SELECT 1"}],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                }
            ],
            "review": {
                "feedback": "기간 조건을 더 명확히 할 것",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
        "planner": {
            "current_step_index": 1,
        },
    }

    messages = build_branch_execution_context_messages(state)

    assert len(messages) == 1
    content = messages[0].content
    assert "Execution context summary:" in content
    assert "Previous reviewer feedback:" in content
    assert "Semantic extraction:" in content
    assert "SQL reference context:" in content
    assert "Auth check:" in content
    assert "Previous passed step texts:" in content
    assert "[Step 0][sqldb_agent] 지난달 매출을 집계했다." in content


def test_build_requirement_segment_context_messages_includes_negatives() -> None:
    state = {
        "requirement_segments": [
            {
                "text": "지난달 지역별 매출을 구해줘",
                "negatives": ["취소 주문 제외", "환불 제외"],
                "resolved_from_history": False,
                "reference_target": "none",
                "reference_summary": "",
                "reference_message_indexes": [],
            }
        ]
    }

    messages = build_requirement_segment_context_messages(state)

    assert len(messages) == 1
    content = messages[0].content
    assert "Segmented requirements:" in content
    assert "취소 주문 제외, 환불 제외" in content
    assert "reference_target=none" in content


def test_build_synthesis_review_context_includes_step_retry_context() -> None:
    state = {
        "user_id": "user-1",
        "department_id": "finance",
        "execution": {
            "context_summary": "이전 step에서 시계열 기준을 먼저 확보했다.",
            "skill_outputs": {
                "sqldb_agent": "월별 매출 집계와 기준 기간을 정리했다.",
            },
            "review": {
                "feedback": "집계 기준이 빠졌다.",
                "passed": False,
                "retry_count": 2,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "retry_same_step",
            },
            "step_outputs": [],
        },
        "planner": {
            "plan": [
                {
                    "route": "sqldb_agent",
                    "source_segment_indexes": [1],
                    "exclusion_filters": ["환불 제외"],
                    "rationale": "매출 집계가 필요하다.",
                    "objective": "지난 분기 매출 합계를 계산한다.",
                    "required_data": ["sales_fact.revenue"],
                    "expected_output": "분기 매출 수치와 집계 기준",
                }
            ],
            "current_step_index": 0,
        },
        "final_response": "분기 매출은 120억 원이다.",
    }

    messages = build_synthesis_review_context_messages(state)

    assert len(messages) == 1
    content = messages[0].content
    assert "Current planner step:" in content
    assert "source_segment_indexes=1" in content
    assert "exclusion_filters=환불 제외" in content
    assert "required_data=sales_fact.revenue" in content
    assert "Current review retry count:" in content
    assert "Previous reviewer feedback:" in content
    assert "Latest step output:" in content
    assert "Reviewer-synthesized analysis context:" not in content
    assert "Accumulated skill outputs:" not in content
    assert "Final response draft:" not in content
    assert "Allowed planner branches:" not in content
    assert "Segmented requirements:" not in content
    assert "Governance feedback:" not in content


def test_build_analysis_context_summary_prefers_current_step_text_output() -> None:
    state = {
        "final_response": "확정된 최종 응답",
        "planner": {"current_step_index": 1},
        "execution": {
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "sqldb_agent",
                    "objective": "이전 step",
                    "expected_output": "이전 결과",
                    "text_output": "step0 text",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "report_agent",
                    "objective": "현재 step",
                    "expected_output": "요약",
                    "text_output": "현재 step text",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                },
            ]
        },
        "messages": [AIMessage(content="리포트 초안 결과")],
    }

    summary = build_analysis_context_summary(state)

    assert "Latest step output:" in summary
    assert "현재 step text" in summary
    assert "확정된 최종 응답" not in summary


def test_build_analysis_context_summary_falls_back_to_current_step_text_output() -> None:
    state = {
        "planner": {"current_step_index": 1},
        "execution": {
            "step_outputs": [
                {
                    "step_index": 1,
                    "route": "report_agent",
                    "objective": "현재 step",
                    "expected_output": "요약",
                    "text_output": "현재 step text fallback",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                }
            ]
        },
    }

    summary = build_analysis_context_summary(state)

    assert "Latest step output:" in summary
    assert "현재 step text fallback" in summary


def test_build_analysis_context_summary_falls_back_to_latest_passed_text_output() -> None:
    state = {
        "planner": {"current_step_index": 2},
        "execution": {
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "sqldb_agent",
                    "objective": "step0",
                    "expected_output": "result0",
                    "text_output": "step0 text",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "report_agent",
                    "objective": "step1",
                    "expected_output": "result1",
                    "text_output": "step1 text latest",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
            ]
        },
    }

    summary = build_analysis_context_summary(state)

    assert "Latest step output:" in summary
    assert "step1 text latest" in summary


def test_build_analysis_context_summary_uses_empty_when_no_step_outputs() -> None:
    state = {
        "planner": {"current_step_index": 0},
        "execution": {"step_outputs": []},
    }

    summary = build_analysis_context_summary(state)

    assert "Latest step output:" in summary
    assert "(empty)" in summary


def test_get_final_response_text_falls_back_to_latest_ai_message() -> None:
    state = {
        "messages": [AIMessage(content="리포트 초안 결과")],
    }

    assert get_final_response_text(state) == "리포트 초안 결과"


def test_get_final_response_text_prefers_latest_step_text_output() -> None:
    state = {
        "execution": {
            "latest_step_index": 1,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "sqldb_agent",
                    "objective": "step0",
                    "expected_output": "result0",
                    "text_output": "step0 text",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "report_agent",
                    "objective": "step1",
                    "expected_output": "result1",
                    "text_output": "step1 text",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                },
            ],
        },
        "messages": [AIMessage(content="fallback ai")],
    }

    assert get_final_response_text(state) == "step1 text"


def test_get_final_response_text_falls_back_to_latest_step_text_output() -> None:
    state = {
        "execution": {
            "latest_step_index": 0,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "viz_agent",
                    "objective": "step0",
                    "expected_output": "result0",
                    "text_output": "viz text only",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                }
            ],
        },
        "messages": [AIMessage(content="fallback ai")],
    }

    assert get_final_response_text(state) == "viz text only"


def test_get_final_response_text_ignores_display_response() -> None:
    state = {
        "display_response": "사용자 출력 텍스트",
        "final_response": "내부 최종 텍스트",
    }

    assert get_final_response_text(state) == "내부 최종 텍스트"


def test_get_display_response_text_prefers_display_response_then_final_response() -> None:
    state = {
        "display_response": "사용자 출력 텍스트",
        "final_response": "내부 최종 텍스트",
    }
    assert get_display_response_text(state) == "사용자 출력 텍스트"
    assert get_display_response_text({"final_response": "내부 최종 텍스트"}) == "내부 최종 텍스트"


def test_build_route_artifacts_for_step_shapes_artifacts_by_route() -> None:
    artifacts = build_route_artifacts_for_step(
        route="sqldb_agent",
        sqldb_artifacts=[{"type": "sql", "language": "sql", "content": "SELECT 1;"}],
    )
    assert artifacts["sqldb"] == [{"type": "sql", "language": "sql", "content": "SELECT 1;"}]
    assert artifacts["chartjs"] == []
    file_route_artifacts = build_route_artifacts_for_step(
        route="files_agent",
        file_artifacts=[{"filename": "output.csv", "path": "/tmp/output.csv"}],
    )
    assert file_route_artifacts["file"] == [{"filename": "output.csv", "path": "/tmp/output.csv"}]


def test_build_route_artifacts_for_step_keeps_empty_when_no_structured_payload() -> None:
    sqldb_artifacts = build_route_artifacts_for_step(route="sqldb_agent")
    code_artifacts = build_route_artifacts_for_step(route="query_agent")
    file_artifacts = build_route_artifacts_for_step(route="files_agent")
    export_artifacts = build_route_artifacts_for_step(route="export_agent")
    in_house_artifacts = build_route_artifacts_for_step(route="in_house_model_agent")

    assert sqldb_artifacts["sqldb"] == []
    assert code_artifacts["query"] == []
    assert file_artifacts["file"] == []
    assert export_artifacts["export"] == []
    assert in_house_artifacts["in_house"] == []


def test_get_final_response_text_returns_empty_placeholder_from_latest_step() -> None:
    state = {
        "execution": {
            "latest_step_index": 0,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "report_agent",
                    "objective": "step0",
                    "expected_output": "result0",
                    "text_output": "(empty)",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                }
            ],
        },
        "messages": [AIMessage(content="fallback ai")],
    }

    assert get_final_response_text(state) == "(empty)"


def test_compose_display_response_text_builds_viz_report_and_step_blocks() -> None:
    state = {
        "final_response": "stale",
        "execution": {
            "latest_step_index": 2,
            "review": {
                "feedback": "",
                "passed": True,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "plan_completed",
            },
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "viz_agent",
                    "objective": "시각화",
                    "expected_output": "차트",
                    "text_output": '월별 매출 차트를 렌더링합니다.\n{"type":"bar"}',
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [{"title": "월별 매출", "config": {"type": "bar"}}],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "sqldb_agent",
                    "objective": "SQL",
                    "expected_output": "집계",
                    "text_output": "```sql\nSELECT month, SUM(revenue) FROM sales GROUP BY month;\n```",
                    "artifacts": {
                        "sqldb": [{"type": "sql", "content": "SELECT month, SUM(revenue) FROM sales GROUP BY month;"}],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 2,
                    "route": "report_agent",
                    "objective": "설명",
                    "expected_output": "리포트",
                    "text_output": "매출은 3월 이후 증가 추세입니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
            ],
        },
    }

    composed = compose_display_response_text(state, fallback_text="stale")
    assert composed == "stale"


def test_build_governance_context_messages_focuses_on_final_output() -> None:
    state = {
        "execution": {
            "context_summary": "리뷰어가 충분하다고 판단했다.",
            "skill_outputs": {},
            "review": {
                "feedback": "",
                "passed": True,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "plan_completed",
            },
        },
        "final_response": "최종 응답 초안",
    }

    messages = build_governance_context_messages(state)

    assert len(messages) == 1
    content = messages[0].content
    assert "Final response to review:" in content
    assert "최종 응답 초안" in content
    assert "Reviewer-synthesized analysis context:" not in content
    assert "Allowed planner branches:" not in content
