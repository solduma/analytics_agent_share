import pytest
from analytics_agent_worker.agent.nodes.preflight_guardrail import preflight_guardrail_node
from langchain_core.messages import HumanMessage


@pytest.mark.asyncio
async def test_preflight_guardrail_interrupt_sets_final_response_without_display_response(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.preflight_guardrail.sanitize_user_message_for_history",
        lambda _text: (
            "개인정보 포함된 문의",
            [{"type": "mobile_phone_number", "label": "휴대전화번호", "masked_value": "010-****-12"}],
        ),
    )

    node = preflight_guardrail_node()
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "messages": [HumanMessage(content="내 번호는 010-1234-1212야")],
        }
    )

    assert result["guardrail_action"] == "interrupt"
    assert "final_response" in result
    assert "display_response" not in result


@pytest.mark.asyncio
async def test_preflight_guardrail_proceed_does_not_set_response_fields(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.preflight_guardrail.sanitize_user_message_for_history",
        lambda text: (text, []),
    )

    node = preflight_guardrail_node()
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "messages": [HumanMessage(content="지난달 매출 분석해줘")],
        }
    )

    assert result["guardrail_action"] == "proceed"
    assert "final_response" not in result
    assert "display_response" not in result
