"""Unit tests for the config-only edit path (_run_config_only_edit)."""

import json

import pytest
from analytics_agent_api.main import _run_config_only_edit
from analytics_agent_core.state import ChartConfigEntry, LLMConfig
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput
from langchain_core.messages import HumanMessage


def _entry(chart_id: str, chart_type: str = "bar") -> ChartConfigEntry:
    return ChartConfigEntry(id=chart_id, config={"type": chart_type, "data": {}})


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini")


def _mock_generate(output: ChartOutput):
    async def _fake(conversation_messages, llm_config):
        return output

    return _fake


@pytest.mark.asyncio
async def test_returns_updated_config_for_target_charts(monkeypatch):
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Revenue (Line)", config={"type": "line", "data": {}})],
    )
    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate(output))

    configs_by_id = {"chart-0": _entry("chart-0", "bar")}
    result = await _run_config_only_edit(["chart-0"], configs_by_id, "change to line", _make_llm_config())

    assert result.action == "edit"
    assert len(result.results) == 1
    assert result.results[0].id == "chart-0"
    assert result.results[0].config["type"] == "line"
    assert result.results[0].title == "Revenue (Line)"
    assert result.reanalysis_triggered is False


@pytest.mark.asyncio
async def test_skips_chart_id_not_in_configs(monkeypatch):
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="T", config={"type": "bar", "data": {}})],
    )
    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate(output))

    configs_by_id = {"chart-0": _entry("chart-0")}
    result = await _run_config_only_edit(["chart-0", "chart-99"], configs_by_id, "make blue", _make_llm_config())

    assert len(result.results) == 1
    assert result.results[0].id == "chart-0"


@pytest.mark.asyncio
async def test_skips_chart_when_should_render_false(monkeypatch):
    monkeypatch.setattr(
        "analytics_agent_api.main.generate_chart_config",
        _mock_generate(ChartOutput(should_render=False)),
    )

    configs_by_id = {"chart-0": _entry("chart-0")}
    result = await _run_config_only_edit(["chart-0"], configs_by_id, "x", _make_llm_config())

    assert result.results == []
    assert result.reanalysis_triggered is False


class _MockTask:
    def __init__(self, result: str = "analysis done"):
        self._result = result

    def get(self, timeout=None):
        return self._result


@pytest.mark.asyncio
async def test_sets_reanalysis_triggered_dispatches_celery(monkeypatch):
    """When needs_reanalysis=True, Celery is dispatched and reanalysis_triggered is set."""
    reanalysis_output = ChartOutput(
        should_render=True,
        needs_reanalysis=True,
        reason="Insufficient data context",
        charts=[ChartItem(title="T", config={"type": "bar", "data": {}})],
    )
    final_output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Re-analysed", config={"type": "line", "data": {}})],
    )
    call_count = 0

    async def _two_phase(conversation_messages, llm_config):
        nonlocal call_count
        call_count += 1
        return reanalysis_output if call_count == 1 else final_output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _two_phase)
    monkeypatch.setattr("analytics_agent_api.main.run_agent_task.delay", lambda _: _MockTask())

    configs_by_id = {"chart-0": _entry("chart-0")}
    result = await _run_config_only_edit(["chart-0"], configs_by_id, "add trend line", _make_llm_config())

    assert result.reanalysis_triggered is True
    assert len(result.results) == 1
    assert result.results[0].config["type"] == "line"


@pytest.mark.asyncio
async def test_context_message_includes_current_config_and_instruction(monkeypatch):
    captured: list = []

    async def _capture(conversation_messages, llm_config):
        captured.extend(conversation_messages)
        return ChartOutput(should_render=False)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _capture)

    config = {"type": "radar", "data": {"labels": ["A"]}}
    configs_by_id = {"chart-0": ChartConfigEntry(id="chart-0", config=config)}
    await _run_config_only_edit(["chart-0"], configs_by_id, "make it blue", _make_llm_config())

    assert len(captured) == 1
    assert isinstance(captured[0], HumanMessage)
    assert json.dumps(config) in captured[0].content
    assert "make it blue" in captured[0].content


@pytest.mark.asyncio
async def test_multiple_target_charts_each_get_own_call(monkeypatch):
    call_count = 0

    async def _count_calls(conversation_messages, llm_config):
        nonlocal call_count
        call_count += 1
        return ChartOutput(
            should_render=True,
            charts=[ChartItem(title=f"Chart {call_count}", config={"type": "bar", "data": {}})],
        )

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _count_calls)

    configs_by_id = {f"chart-{i}": _entry(f"chart-{i}") for i in range(3)}
    result = await _run_config_only_edit(
        ["chart-0", "chart-1", "chart-2"], configs_by_id, "make bars red", _make_llm_config()
    )

    assert call_count == 3
    assert len(result.results) == 3
