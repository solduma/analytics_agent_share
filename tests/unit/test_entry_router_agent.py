import pytest
from analytics_agent_worker.agent.nodes.entry_router_agent import entry_router_agent_node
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
        self.structured = _DummyStructuredLLM(structured_result)

    def with_structured_output(self, *_args, **_kwargs):
        return self.structured


@pytest.mark.asyncio
async def test_entry_router_sets_chat_route_and_updates_tokens(monkeypatch) -> None:
    parsed = type("Parsed", (), {"route": "chat", "rationale": "인사/가능 범위 문의"})()
    llm = _DummyLLM(
        {
            "parsed": parsed,
            "raw": AIMessage(content='{"route":"chat"}'),
            "parsing_error": None,
        }
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.entry_router_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.entry_router_agent.read_prompt_text",
        lambda _key: "entry router prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.entry_router_agent.extract_usage",
        lambda _raw: (3, 2, 5),
    )

    node = entry_router_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 7,
        "history_messages": [AIMessage(content="이전 응답")],
        "sanitized_messages": [HumanMessage(content="안녕하세요, 뭘 할 수 있어요?")],
    }

    result = await node(state)

    assert result["routing"]["entry_route"] == "chat"
    assert result["routing"]["rationale"] == "인사/가능 범위 문의"
    assert result["routing"]["selected_branch"] == ""
    assert result["run_total_tokens"] == 12


@pytest.mark.asyncio
async def test_entry_router_raises_when_parsing_error_present(monkeypatch) -> None:
    llm = _DummyLLM(
        {
            "parsed": None,
            "raw": AIMessage(content="{}"),
            "parsing_error": ValueError("bad parse"),
        }
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.entry_router_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.entry_router_agent.read_prompt_text",
        lambda _key: "entry router prompt",
    )

    node = entry_router_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "sanitized_messages": [HumanMessage(content="분석 말고 농담 해줘")],
    }

    with pytest.raises(ValueError, match="bad parse"):
        await node(state)
