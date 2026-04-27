import pytest
from analytics_agent_worker.agent.nodes.governance_pii_checker_agent import (
    governance_pii_checker_agent_node,
)
from analytics_agent_worker.tools.state_accessors import get_final_response_text
from langchain_core.messages import AIMessage, HumanMessage


class _DummyStructuredLLM:
    def __init__(self, result):
        self._result = result
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self._result


class _DummyLLM:
    def __init__(self, structured_result):
        self.structured_result = structured_result
        self.structured = _DummyStructuredLLM(structured_result)

    def with_structured_output(self, *_args, **_kwargs):
        return self.structured


@pytest.mark.asyncio
async def test_governance_checker_uses_only_final_response_context(monkeypatch) -> None:
    llm = _DummyLLM(
        {
            "parsed": type(
                "Parsed",
                (),
                {"passed": True, "feedback": "ok", "safe_user_message": None},
            )(),
            "raw": AIMessage(content='{"passed": true, "feedback": "ok"}'),
            "parsing_error": None,
        }
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.read_prompt_text",
        lambda _key: "governance prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )

    node = governance_pii_checker_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "history_messages": [HumanMessage(content="과거 대화")],
        "sanitized_messages": [HumanMessage(content="현재 사용자 질문")],
        "messages": [AIMessage(content="이전 ai 메시지")],
        "final_response": "최종 응답 초안",
        "execution": {"review": {}},
    }

    result = await node(state)

    assert result["final_response"] == "최종 응답 초안"
    assert "display_response" not in result
    assert [type(message).__name__ for message in llm.structured.messages] == ["SystemMessage", "HumanMessage"]
    assert llm.structured.messages[0].content == "governance prompt"
    assert llm.structured.messages[1].content == "Final response to review:\n최종 응답 초안"


@pytest.mark.asyncio
async def test_governance_checker_rewrites_failed_response_and_updates_final_response(monkeypatch) -> None:
    llm = _DummyLLM(
        {
            "parsed": type(
                "Parsed",
                (),
                {
                    "passed": False,
                    "feedback": "공격적 표현 포함",
                    "safe_user_message": "조금 더 차분한 표현으로 다시 안내드릴게요.",
                },
            )(),
            "raw": AIMessage(content='{"passed": false, "feedback": "공격적 표현 포함"}'),
            "parsing_error": None,
        }
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.read_prompt_text",
        lambda _key: "governance prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.governance_pii_checker_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )

    node = governance_pii_checker_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "messages": [AIMessage(content="원래 응답")],
        "final_response": "원래 응답",
        "execution": {"review": {}},
    }

    result = await node(state)

    assert result["final_response"] == "조금 더 차분한 표현으로 다시 안내드릴게요."
    assert "display_response" not in result
    assert get_final_response_text(result) == "조금 더 차분한 표현으로 다시 안내드릴게요."
    assert result["messages"][0].content == "조금 더 차분한 표현으로 다시 안내드릴게요."
