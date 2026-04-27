from analytics_agent_worker.agent.nodes.requirements_segmenter_agent import (
    RequirementSegmentOutputItem,
    _build_history_reference,
    _normalize_segment_output,
)
from langchain_core.messages import AIMessage, HumanMessage


def test_normalize_segment_output_maps_assistant_history_reference_indexes() -> None:
    history_messages = [
        HumanMessage(content="너가 할 수 있는 역할이 뭐야?"),
        AIMessage(content="저는 분석 결과를 요약하고 구조화해 전달합니다."),
    ]
    _, display_index_map = _build_history_reference(history_messages)

    normalized = _normalize_segment_output(
        RequirementSegmentOutputItem(
            text="직전 assistant 응답의 핵심 내용을 표 형식으로 정리해줘",
            negatives=[],
            resolved_from_history=True,
            reference_target="assistant_response",
            reference_summary="assistant의 역할 소개",
            reference_message_indexes=[2],
        ),
        display_index_map=display_index_map,
        history_messages=history_messages,
    )

    assert normalized["resolved_from_history"] is True
    assert normalized["reference_target"] == "assistant_response"
    assert normalized["reference_summary"] == "assistant의 역할 소개"
    assert normalized["reference_message_indexes"] == [1]


def test_normalize_segment_output_falls_back_to_latest_assistant_message() -> None:
    history_messages = [
        HumanMessage(content="안내해줘"),
        AIMessage(content="이전 assistant 응답입니다."),
    ]

    normalized = _normalize_segment_output(
        RequirementSegmentOutputItem(
            text="이전 assistant 응답을 요약해줘",
            negatives=[],
            resolved_from_history=True,
            reference_target="assistant_response",
            reference_summary="직전 assistant 응답",
            reference_message_indexes=[],
        ),
        display_index_map={},
        history_messages=history_messages,
    )

    assert normalized["reference_message_indexes"] == [1]
