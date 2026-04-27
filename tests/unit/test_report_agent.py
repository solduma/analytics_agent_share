import pytest
from analytics_agent_worker.agent.nodes.report_agent import report_agent_node
from langchain_core.messages import AIMessage


class _DummyLLM:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        return self.result


@pytest.mark.asyncio
async def test_report_agent_does_not_require_capability_tool_binding(monkeypatch) -> None:
    llm = _DummyLLM(AIMessage(content="요약 결과"))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.read_prompt_text",
        lambda _key: "report prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.build_planner_step_input_messages",
        lambda _state, _prompt: [],
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.build_branch_execution_context_messages",
        lambda _state: [],
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.report_agent.upsert_current_execution_step_output",
        lambda _state, *, text_output, artifacts: [
            {
                "step_index": 0,
                "route": "report_agent",
                "objective": "",
                "expected_output": "",
                "text_output": text_output,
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
    )

    node = report_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {"current_step_index": 0},
    }

    result = await node(state)

    assert result["messages"][0].content == "요약 결과"
    assert result["run_total_tokens"] == 2
    assert len(llm.calls) == 1
