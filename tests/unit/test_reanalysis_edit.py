"""Unit tests for the full re-analysis path (_dispatch_reanalysis and reanalysis branch in _run_config_only_edit)."""

import json

import pytest
from analytics_agent_api.main import _dispatch_reanalysis, _run_config_only_edit
from analytics_agent_core.state import ChartConfigEntry, LLMConfig
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput


def _entry(chart_id: str, chart_type: str = "bar") -> ChartConfigEntry:
    return ChartConfigEntry(id=chart_id, config={"type": chart_type, "data": {}})


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini")


class _MockTask:
    def __init__(self, result: str):
        self._result = result

    def get(self, timeout=None):
        return self._result


@pytest.mark.asyncio
async def test_dispatch_reanalysis_calls_celery_and_returns_result(monkeypatch):
    """_dispatch_reanalysis dispatches run_agent_task, awaits result, calls generate_chart_config."""
    captured_messages: list = []
    captured_gen_messages: list = []

    def _mock_delay(messages):
        captured_messages.extend(messages)
        return _MockTask("Analysis: revenue increased by 20% in Q2")

    monkeypatch.setattr("analytics_agent_api.main.run_agent_task.delay", _mock_delay)

    async def _mock_generate(conversation_messages, llm_config):
        captured_gen_messages.extend(conversation_messages)
        return ChartOutput(
            should_render=True,
            charts=[ChartItem(title="Q2 Revenue (Line)", config={"type": "line", "data": {}})],
        )

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    entry = _entry("chart-0", "bar")
    result = await _dispatch_reanalysis("add trend line", entry, _make_llm_config())

    assert result is not None
    assert result.id == "chart-0"
    assert result.config["type"] == "line"
    assert result.title == "Q2 Revenue (Line)"

    # Celery task received the instruction + current config
    assert len(captured_messages) == 1
    assert "add trend line" in captured_messages[0]["content"]
    assert json.dumps(entry.config) in captured_messages[0]["content"]

    # generate_chart_config received the analysis text + instruction
    assert len(captured_gen_messages) == 1
    assert "Analysis: revenue increased" in captured_gen_messages[0].content
    assert "add trend line" in captured_gen_messages[0].content


@pytest.mark.asyncio
async def test_dispatch_reanalysis_returns_none_when_generate_yields_no_chart(monkeypatch):
    monkeypatch.setattr(
        "analytics_agent_api.main.run_agent_task.delay",
        lambda _: _MockTask("No relevant data found"),
    )

    async def _no_chart(*_a, **_kw):
        return None

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _no_chart)

    result = await _dispatch_reanalysis("show trend", _entry("chart-0"), _make_llm_config())
    assert result is None


@pytest.mark.asyncio
async def test_run_config_only_edit_triggers_reanalysis_on_needs_reanalysis(monkeypatch):
    """When generate_chart_config signals needs_reanalysis, _dispatch_reanalysis is invoked."""
    reanalysis_output = ChartOutput(
        should_render=True,
        needs_reanalysis=True,
        reason="Insufficient data",
        charts=[ChartItem(title="placeholder", config={"type": "bar", "data": {}})],
    )
    reanalysis_final = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Trend (Re-analysed)", config={"type": "line", "data": {}})],
    )
    call_count = 0

    async def _mock_generate(conversation_messages, llm_config):
        nonlocal call_count
        call_count += 1
        return reanalysis_output if call_count == 1 else reanalysis_final

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)
    monkeypatch.setattr(
        "analytics_agent_api.main.run_agent_task.delay",
        lambda _: _MockTask("Full analysis complete"),
    )

    configs_by_id = {"chart-0": _entry("chart-0", "bar")}
    result = await _run_config_only_edit(["chart-0"], configs_by_id, "add trend", _make_llm_config())

    assert result.reanalysis_triggered is True
    assert len(result.results) == 1
    assert result.results[0].config["type"] == "line"
    assert result.results[0].title == "Trend (Re-analysed)"
    assert call_count == 2  # initial call + post-reanalysis call
