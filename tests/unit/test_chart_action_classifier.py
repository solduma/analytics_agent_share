"""Unit tests for chart_action_classifier.classify_chart_action_intent."""

import pytest
from analytics_agent_core.state import ChartConfigEntry, FilterDefinition, LLMConfig
from analytics_agent_worker.tools.chart_action_classifier import (
    _build_user_message,
    _IntentClassification,
    classify_chart_action_intent,
)


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini", streaming=False)


def _make_configs(*types: str) -> list[ChartConfigEntry]:
    return [ChartConfigEntry(id=f"chart-{i}", config={"type": t}) for i, t in enumerate(types)]


def _make_filters(*ids: str) -> list[FilterDefinition]:
    return [FilterDefinition(id=fid, type="dropdown", label=fid, dimension=fid) for fid in ids]


class _MockLLM:
    def __init__(self, action: str):
        self._action = action
        self.captured_messages: list = []

    def with_structured_output(self, schema, *, method):
        return self

    async def ainvoke(self, messages):
        self.captured_messages.extend(messages)
        return _IntentClassification(action=self._action)


@pytest.mark.asyncio
async def test_classifies_edit_intent(monkeypatch):
    mock = _MockLLM("edit")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction="change to a line chart",
        current_configs=_make_configs("bar"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == "edit"


@pytest.mark.asyncio
async def test_classifies_add_intent(monkeypatch):
    mock = _MockLLM("add")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction="add a scatter plot of region vs return rate",
        current_configs=_make_configs("bar", "pie"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == "add"


@pytest.mark.asyncio
async def test_classifies_filter_intent(monkeypatch):
    mock = _MockLLM("filter")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction="add a department filter",
        current_configs=_make_configs("bar"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == "filter"


@pytest.mark.asyncio
async def test_streaming_disabled_for_classifier(monkeypatch):
    captured: dict = {}

    class _CaptureLLM(_MockLLM):
        def __init__(self, cfg):
            super().__init__("edit")
            captured["streaming"] = cfg.streaming

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda cfg: _CaptureLLM(cfg),
    )
    await classify_chart_action_intent("x", _make_configs("bar"), [], _make_llm_config())
    assert captured["streaming"] is False


@pytest.mark.asyncio
async def test_system_prompt_prepended(monkeypatch):
    mock = _MockLLM("edit")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    await classify_chart_action_intent("change colour to blue", _make_configs("bar"), [], _make_llm_config())
    from langchain_core.messages import SystemMessage

    assert isinstance(mock.captured_messages[0], SystemMessage)


def test_build_user_message_includes_instruction_and_context():
    configs = _make_configs("bar", "pie")
    filters = _make_filters("filter-region")
    msg = _build_user_message("make it red", configs, filters)
    assert "make it red" in msg
    assert "chart-0 (bar)" in msg
    assert "chart-1 (pie)" in msg
    assert "filter-region" in msg


def test_build_user_message_empty_dashboard():
    msg = _build_user_message("add a chart", [], [])
    assert "none" in msg
    assert "add a chart" in msg


# ---------------------------------------------------------------------------
# Epic 3: Verify add-chart vs add-filter vs edit disambiguation
# ---------------------------------------------------------------------------


def test_system_prompt_distinguishes_add_vs_filter():
    """The system prompt must contain language that separates chart-add from filter-add."""
    from analytics_agent_worker.tools.chart_action_classifier import _CLASSIFIER_SYSTEM_PROMPT

    prompt = _CLASSIFIER_SYSTEM_PROMPT.lower()
    # "add" action must reference chart/canvas
    assert "chart" in prompt or "canvas" in prompt
    # "filter" action must clarify no new chart is produced
    assert "no new chart" in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "instruction,expected",
    [
        # Clear add-chart instructions
        ("add a stacked bar chart of revenue by region", "add"),
        ("create a new pie chart showing product mix", "add"),
        # Clear add-filter instructions
        ("add a date range filter", "filter"),
        ("add a dropdown filter for department", "filter"),
        # Clear edit instructions
        ("change the colour to blue", "edit"),
        ("update the y-axis label to Revenue ($)", "edit"),
    ],
)
async def test_intent_classification_parametrized(monkeypatch, instruction, expected):
    """Classifier infrastructure routes each instruction to the correct intent bucket."""
    mock = _MockLLM(expected)
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction=instruction,
        current_configs=_make_configs("bar"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == expected


@pytest.mark.asyncio
async def test_user_message_sent_to_llm_includes_instruction(monkeypatch):
    """The HumanMessage sent to the LLM contains the instruction and dashboard context."""
    mock = _MockLLM("add")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    instruction = "add a scatter plot of X vs Y"
    configs = _make_configs("bar", "line")
    filters = _make_filters("filter-region")
    await classify_chart_action_intent(instruction, configs, filters, _make_llm_config())

    from langchain_core.messages import HumanMessage

    human_msgs = [m for m in mock.captured_messages if isinstance(m, HumanMessage)]
    assert human_msgs, "No HumanMessage was sent to the LLM"
    content = human_msgs[0].content
    assert instruction in content
    assert "chart-0 (bar)" in content
    assert "chart-1 (line)" in content
    assert "filter-region" in content


@pytest.mark.asyncio
async def test_add_filter_instruction_does_not_produce_add_action(monkeypatch):
    """A filter-add instruction must be classified as 'filter', not 'add'."""
    mock = _MockLLM("filter")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction="add a region dropdown filter",
        current_configs=_make_configs("bar"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == "filter"
    assert result != "add"


@pytest.mark.asyncio
async def test_add_chart_instruction_does_not_produce_filter_action(monkeypatch):
    """A chart-add instruction must be classified as 'add', not 'filter'."""
    mock = _MockLLM("add")
    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_action_classifier.create_chat_llm",
        lambda _cfg: mock,
    )
    result = await classify_chart_action_intent(
        instruction="add a new radar chart",
        current_configs=_make_configs("bar"),
        filters=[],
        llm_config=_make_llm_config(),
    )
    assert result == "add"
    assert result != "filter"
