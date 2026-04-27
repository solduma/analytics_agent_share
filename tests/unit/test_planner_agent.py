import json

from analytics_agent_worker.agent.nodes.planner_agent import (
    NormalizedPlannerDecision,
    _build_history_summary_shortcut_decision,
    _build_planner_messages,
    _build_planner_response,
    _normalize_planner_decision,
    _serialize_normalized_planner_output,
)
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel


class PlannerStepStub(BaseModel):
    route: object
    source_segment_indexes: list[int]
    exclusion_filters: list[str]
    rationale: str
    objective: str
    required_data: list[str]
    expected_output: str


class PlannerResultStub(BaseModel):
    sufficient_info: bool
    plan: list[PlannerStepStub]
    analysis_goal: str
    data_readiness: str
    missing_information: list[str]
    clarifying_questions: list[str]


def test_normalize_planner_decision_downgrades_empty_plan_when_marked_sufficient() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=True,
        plan=[],
        analysis_goal="지난 분기 매출 분석",
        data_readiness="실행 step이 비어 있어 바로 진행할 수 없다",
        missing_information=[],
        clarifying_questions=["어떤 매출 기준을 사용할까요?"],
    )

    decision = _normalize_planner_decision(parsed_result)

    assert decision.sufficient_info is False
    assert decision.plan == []
    assert decision.data_readiness == "실행 step이 비어 있어 바로 진행할 수 없다"
    assert "현재 정보가 부족합니다." in decision.followup_message
    assert "- 부족한 부분: 실행 step이 비어 있어 바로 진행할 수 없다" in decision.followup_message
    assert "- 추가 확인 정보 (선택)" in decision.followup_message
    assert "어떤 매출 기준을 사용할까요?" in decision.followup_message


def test_normalize_planner_decision_shows_only_one_required_input_in_followup() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=False,
        plan=[],
        analysis_goal="매출 차트 생성",
        data_readiness="핵심 입력이 부족하다",
        missing_information=["매출 데이터", "집계 기간", "차트 유형"],
        clarifying_questions=["어느 기간으로 볼까요?", "어떤 차트가 좋을까요?"],
    )

    decision = _normalize_planner_decision(parsed_result)

    assert "- 매출 데이터 (필수)" in decision.followup_message
    assert "- 집계 기간 (필수)" not in decision.followup_message
    assert "- 차트 유형 (필수)" not in decision.followup_message
    assert "- 추가 확인 정보 (선택)" in decision.followup_message
    assert decision.followup_message.count("- 추가 확인 정보 (선택)") == 1
    assert "어느 기간으로 볼까요?" in decision.followup_message
    assert "어떤 차트가 좋을까요?" in decision.followup_message


def test_normalize_planner_decision_keeps_non_empty_plan_when_sufficient() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=True,
        plan=[
            PlannerStepStub(
                route=type("RouteStub", (), {"value": "sqldb_agent"})(),
                source_segment_indexes=[1],
                exclusion_filters=["취소 주문 제외"],
                rationale="매출 집계가 필요하다.",
                objective="분기 매출을 집계한다.",
                required_data=["sales_fact.revenue"],
                expected_output="분기 매출 수치",
            )
        ],
        analysis_goal="지난 분기 매출 분석",
        data_readiness="조회 기준이 충분해 바로 진행 가능하다",
        missing_information=[],
        clarifying_questions=[],
    )

    decision = _normalize_planner_decision(parsed_result)

    assert decision.sufficient_info is True
    assert decision.plan == [
        {
            "route": "sqldb_agent",
            "source_segment_indexes": [1],
            "exclusion_filters": ["취소 주문 제외"],
            "rationale": "매출 집계가 필요하다.",
            "objective": "분기 매출을 집계한다.",
            "required_data": ["sales_fact.revenue"],
            "expected_output": "분기 매출 수치",
        },
        {
            "route": "report_agent",
            "source_segment_indexes": [1],
            "exclusion_filters": ["취소 주문 제외"],
            "rationale": "앞선 단계 결과를 최종 사용자 설명으로 정리하기 위해 report_agent를 마지막 단계로 고정한다.",
            "objective": "앞선 단계 산출물을 사용자 관점에서 이해하기 쉬운 설명으로 통합한다.",
            "required_data": ["sales_fact.revenue", "previous step outputs"],
            "expected_output": "최종 설명/요약 보고서",
        },
    ]
    assert decision.data_readiness == "조회 기준이 충분해 바로 진행 가능하다"
    assert decision.followup_message == ""


def test_normalize_planner_decision_deduplicates_report_step_to_terminal_only() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=True,
        plan=[
            PlannerStepStub(
                route=type("RouteStub", (), {"value": "report_agent"})(),
                source_segment_indexes=[1],
                exclusion_filters=[],
                rationale="중간 요약",
                objective="중간 결과를 요약한다.",
                required_data=["중간 결과"],
                expected_output="중간 요약",
            ),
            PlannerStepStub(
                route=type("RouteStub", (), {"value": "query_agent"})(),
                source_segment_indexes=[1],
                exclusion_filters=[],
                rationale="코드 생성이 필요하다.",
                objective="집계 코드를 생성한다.",
                required_data=["집계 기준"],
                expected_output="코드 결과",
            ),
            PlannerStepStub(
                route=type("RouteStub", (), {"value": "report_agent"})(),
                source_segment_indexes=[1],
                exclusion_filters=[],
                rationale="최종 정리",
                objective="최종 결과를 정리한다.",
                required_data=["코드 결과"],
                expected_output="최종 요약",
            ),
        ],
        analysis_goal="코드와 설명을 함께 제공한다.",
        data_readiness="ready",
        missing_information=[],
        clarifying_questions=[],
    )

    decision = _normalize_planner_decision(parsed_result)

    assert [step["route"] for step in decision.plan] == ["query_agent", "report_agent"]
    assert decision.plan[-1]["rationale"] == "최종 정리"


def test_serialize_normalized_planner_output_matches_followup_state() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=True,
        plan=[],
        analysis_goal="지난 분기 매출 분석",
        data_readiness="실행 step이 비어 있어 바로 진행할 수 없다",
        missing_information=[],
        clarifying_questions=["어떤 매출 기준을 사용할까요?"],
    )

    decision = _normalize_planner_decision(parsed_result)
    serialized = _serialize_normalized_planner_output(
        parsed_result,
        decision,
    )
    payload = json.loads(serialized)

    assert payload["sufficient_info"] is False
    assert payload["plan"] == []
    assert payload["data_readiness"] == "실행 step이 비어 있어 바로 진행할 수 없다"
    assert payload["clarifying_questions"] == ["어떤 매출 기준을 사용할까요?"]


def test_build_history_summary_shortcut_decision_routes_to_report_agent() -> None:
    state = {
        "sanitized_messages": [HumanMessage(content="직전 assistant 응답의 핵심 내용을 표 형식으로 정리해줘")],
        "history_messages": [AIMessage(content="저는 분석 결과를 요약하고 구조화해 전달합니다.")],
        "requirement_segments": [
            {
                "text": "직전 assistant 응답의 핵심 내용을 표 형식으로 정리해줘",
                "negatives": [],
                "resolved_from_history": True,
                "reference_target": "assistant_response",
                "reference_summary": "assistant의 역할 소개",
                "reference_message_indexes": [0],
            }
        ],
    }

    decision = _build_history_summary_shortcut_decision(state)

    assert decision is not None
    assert decision.sufficient_info is True
    assert decision.plan == [
        {
            "route": "report_agent",
            "source_segment_indexes": [1],
            "exclusion_filters": [],
            "rationale": "이 요청은 이전 assistant 응답을 바탕으로 한 후속 요약/구조화 작업이므로 report_agent가 바로 처리할 수 있다.",
            "objective": "직전 assistant 응답의 핵심 내용을 표 형식으로 정리해줘",
            "required_data": ["referenced assistant response"],
            "expected_output": "참조된 assistant 응답을 현재 요청 형식에 맞게 정리한 결과",
        }
    ]


def test_build_history_summary_shortcut_decision_skips_execution_intent_even_with_history_reference() -> None:
    state = {
        "sanitized_messages": [HumanMessage(content="라인차트로 그려줘")],
        "history_messages": [AIMessage(content="예시용 매출액 데이터를 막대차트로 렌더링합니다.")],
        "requirement_segments": [
            {
                "text": "예시용 매출액 데이터를 라인차트로 그려줘",
                "negatives": [],
                "resolved_from_history": True,
                "reference_target": "assistant_response",
                "reference_summary": "직전 assistant 응답의 막대차트 렌더링 내용",
                "reference_message_indexes": [0],
            }
        ],
    }

    decision = _build_history_summary_shortcut_decision(state)

    assert decision is None


def test_build_planner_messages_include_referenced_history_inputs() -> None:
    state = {
        "history_messages": [AIMessage(content="저는 분석 결과를 요약하고 구조화해 전달합니다.")],
        "requirement_segments": [
            {
                "text": "직전 assistant 응답의 핵심 내용을 표 형식으로 정리해줘",
                "negatives": [],
                "resolved_from_history": True,
                "reference_target": "assistant_response",
                "reference_summary": "assistant의 역할 소개",
                "reference_message_indexes": [0],
            }
        ],
    }

    messages = _build_planner_messages(state, "planner system prompt")

    assert isinstance(messages[0], SystemMessage)
    content = messages[1].content
    assert "Referenced history inputs:" in content
    assert "history_messages[0]" in content
    assert "assistant의 역할 소개" in content


def test_build_planner_messages_include_hitl_edit_instruction_context() -> None:
    state = {
        "requirement_segments": [
            {
                "text": "지난달 매출을 지역별로 분석해줘",
                "negatives": [],
                "resolved_from_history": False,
                "reference_target": "none",
                "reference_summary": "",
                "reference_message_indexes": [],
            }
        ],
        "hitl": {
            "status": "edit_requested",
            "edit_instruction": "시각화보다 표 중심으로 간단히",
        },
    }

    messages = _build_planner_messages(state, "planner system prompt")
    content = messages[1].content

    assert "Plan revision requested by user:" in content
    assert "시각화보다 표 중심으로 간단히" in content


def test_build_planner_response_sets_final_response_only_when_followup_is_required() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=True,
        plan=[
            PlannerStepStub(
                route="sqldb_agent",
                source_segment_indexes=[1],
                exclusion_filters=[],
                rationale="매출 집계",
                objective="분기 매출 집계",
                required_data=["sales_fact.revenue"],
                expected_output="분기 매출 수치",
            )
        ],
        analysis_goal="지난 분기 매출 분석",
        data_readiness="ready",
        missing_information=[],
        clarifying_questions=[],
    )
    decision = NormalizedPlannerDecision(
        sufficient_info=True,
        plan=[
            {
                "route": "sqldb_agent",
                "source_segment_indexes": [1],
                "exclusion_filters": [],
                "rationale": "매출 집계",
                "objective": "분기 매출 집계",
                "required_data": ["sales_fact.revenue"],
                "expected_output": "분기 매출 수치",
            }
        ],
        data_readiness="ready",
        followup_message="",
    )

    response = _build_planner_response({}, parsed_result, decision, run_total_tokens=3)

    assert "final_response" not in response
    assert "messages" not in response


def test_build_planner_response_sets_followup_final_response_when_info_is_insufficient() -> None:
    parsed_result = PlannerResultStub(
        sufficient_info=False,
        plan=[],
        analysis_goal="지난 분기 매출 분석",
        data_readiness="need_more_info",
        missing_information=["기간"],
        clarifying_questions=["어떤 기간인가요?"],
    )
    decision = NormalizedPlannerDecision(
        sufficient_info=False,
        plan=[],
        data_readiness="need_more_info",
        followup_message="기간을 알려주시면 바로 진행할게요.",
    )

    response = _build_planner_response({}, parsed_result, decision, run_total_tokens=3)

    assert response["final_response"] == "기간을 알려주시면 바로 진행할게요."
    assert response["messages"][0].content == "기간을 알려주시면 바로 진행할게요."
    assert response["routing"]["post_history_destination"] == "planner_followup"
