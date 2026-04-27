"""Unit tests for chart_generator.generate_chart_config."""

import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.tools.chart_generator import generate_chart_config
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini", streaming=True)


def _bar_chart_item() -> ChartItem:
    return ChartItem(
        title="Monthly Revenue",
        config={"type": "bar", "data": {"labels": ["Jan"], "datasets": [{"data": [100]}]}},
    )


@pytest.mark.asyncio
async def test_returns_none_when_no_prompt_configured(monkeypatch):
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "",
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="show me a bar chart")],
        llm_config=_make_llm_config(),
    )

    assert result is None


@pytest.mark.asyncio
async def test_returns_chart_output_when_llm_signals_render(monkeypatch):
    expected = ChartOutput(
        should_render=True,
        charts=[_bar_chart_item()],
    )

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            return expected

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="show a 3-chart dashboard")],
        llm_config=_make_llm_config(),
    )

    assert result is not None
    assert result.should_render is True
    assert len(result.charts) == 1
    assert result.charts[0].title == "Monthly Revenue"
    assert result.charts[0].config["type"] == "bar"


@pytest.mark.asyncio
async def test_returns_multiple_charts_for_dashboard_request(monkeypatch):
    expected = ChartOutput(
        should_render=True,
        charts=[
            ChartItem(title="Revenue", config={"type": "bar", "data": {}}),
            ChartItem(title="Share", config={"type": "pie", "data": {}}),
            ChartItem(title="Metrics", config={"type": "radar", "data": {}}),
        ],
    )

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            return expected

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="show a 3-chart dashboard")],
        llm_config=_make_llm_config(),
    )

    assert result is not None
    assert result.should_render is True
    assert len(result.charts) == 3
    assert {c.config["type"] for c in result.charts} == {"bar", "pie", "radar"}


@pytest.mark.asyncio
async def test_disables_streaming_for_structured_output(monkeypatch):
    captured_config: dict = {}

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def __init__(self, config):
            captured_config["streaming"] = config.streaming

        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            return ChartOutput(should_render=False)

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda cfg: _MockLLM(cfg),
    )

    await generate_chart_config(
        conversation_messages=[],
        llm_config=_make_llm_config(),
    )

    assert captured_config["streaming"] is False


@pytest.mark.asyncio
async def test_system_prompt_is_prepended_to_messages(monkeypatch):
    captured_messages: list = []

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "CHART SYSTEM PROMPT",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            captured_messages.extend(messages)
            return ChartOutput(should_render=False)

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    user_msg = HumanMessage(content="make a pie chart")
    await generate_chart_config(
        conversation_messages=[user_msg],
        llm_config=_make_llm_config(),
    )

    assert len(captured_messages) == 2
    assert captured_messages[0].content == "CHART SYSTEM PROMPT"
    assert captured_messages[1] is user_msg


@pytest.mark.asyncio
async def test_retries_when_chart_type_unrecognised(monkeypatch):
    call_count = 0
    bad_output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Bad", config={"type": "unknown_type", "data": {}})],
    )
    good_output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Good", config={"type": "bar", "data": {}})],
    )

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            nonlocal call_count
            call_count += 1
            return bad_output if call_count == 1 else good_output

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="show a chart")],
        llm_config=_make_llm_config(),
    )

    assert call_count == 2
    assert result is good_output


@pytest.mark.asyncio
async def test_returns_result_on_retry_after_output_parser_exception(monkeypatch):
    """First call raises OutputParserException (malformed LLM output); second call succeeds."""
    call_count = 0
    good_output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Chart", config={"type": "bar", "data": {}})],
    )

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise OutputParserException("malformed JSON")
            return good_output

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="add a filter")],
        llm_config=_make_llm_config(),
    )

    assert call_count == 2
    assert result is good_output


@pytest.mark.asyncio
async def test_returns_none_when_output_parser_exception_on_both_retries(monkeypatch):
    """Both attempts raise OutputParserException — function must return None, not propagate."""
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            raise OutputParserException("malformed JSON every time")

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content="add a filter")],
        llm_config=_make_llm_config(),
    )

    assert result is None
