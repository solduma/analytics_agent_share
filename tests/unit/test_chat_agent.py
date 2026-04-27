import pytest
from analytics_agent_worker.agent.nodes.chat_agent import chat_agent_node
from langchain_core.messages import AIMessage, HumanMessage


class _DummyCapabilityTool:
    name = "get_department_capabilities"

    def invoke(self, _payload):
        return "가능한 작업: 요약, 분석, 시각화"


class _DummyBoundLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        return self._responses.pop(0)


class _DummyLLM:
    def __init__(self, responses):
        self._bound = _DummyBoundLLM(responses)

    def bind_tools(self, _tools):
        return self._bound


@pytest.mark.asyncio
async def test_chat_agent_calls_capability_tool_and_returns_final_response(monkeypatch) -> None:
    first = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "call-1",
                "name": "get_department_capabilities",
                "args": {},
            }
        ],
    )
    second = AIMessage(content="안녕하세요. 현재 부서에서는 분석 요약과 시각화 요청을 도와드릴 수 있습니다.")
    llm = _DummyLLM([first, second])

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.chat_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.chat_agent.read_prompt_text",
        lambda _key: "chat prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.chat_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.chat_agent.make_department_capability_tool",
        lambda _department_id: _DummyCapabilityTool(),
    )

    node = chat_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "history_messages": [AIMessage(content="이전 답변")],
        "sanitized_messages": [HumanMessage(content="무엇을 할 수 있어?")],
    }

    result = await node(state)

    assert result["final_response"].startswith("안녕하세요")
    assert result["messages"][0].content.startswith("안녕하세요")
    assert result["run_total_tokens"] == 4
    assert len(llm._bound.calls) == 2
