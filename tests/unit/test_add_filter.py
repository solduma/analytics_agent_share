"""Unit tests for the filter-only path (_run_add_filter)."""

import pytest
from analytics_agent_api.main import _run_add_filter
from analytics_agent_core.state import ChartConfigEntry, FilterDefinition, LLMConfig
from analytics_agent_worker.tools.chart_schemas import ChartOutput


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini")


def _filter(fid: str, ftype: str = "dropdown") -> FilterDefinition:
    return FilterDefinition(id=fid, type=ftype, label=fid, dimension=fid)


def _entry(chart_id: str) -> ChartConfigEntry:
    return ChartConfigEntry(id=chart_id, config={"type": "bar"})


@pytest.mark.asyncio
async def test_returns_filter_response_with_new_filters(monkeypatch):
    region_filter = _filter("filter-region")
    output = ChartOutput(should_render=False, filters=[region_filter])

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_filter("add a region filter", [], [], _make_llm_config())

    assert result.action == "filter"
    assert result.id is None
    assert result.reanalysis_triggered is False
    assert len(result.new_filters) == 1
    assert result.new_filters[0].id == "filter-region"


@pytest.mark.asyncio
async def test_returns_empty_filters_when_generate_yields_none(monkeypatch):
    async def _mock_generate(msgs, llm_config):
        return None

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_filter("add a filter", [], [], _make_llm_config())

    assert result.action == "filter"
    assert result.new_filters == []


@pytest.mark.asyncio
async def test_returns_empty_filters_when_output_has_no_filters(monkeypatch):
    async def _mock_generate(msgs, llm_config):
        return ChartOutput(should_render=False)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_filter("add a filter", [], [], _make_llm_config())

    assert result.new_filters == []


@pytest.mark.asyncio
async def test_context_includes_existing_charts_and_filters(monkeypatch):
    captured: list = []

    async def _capture(msgs, llm_config):
        captured.extend(msgs)
        return ChartOutput(should_render=False)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _capture)

    configs = [_entry("chart-0")]
    existing = [_filter("filter-region")]
    await _run_add_filter("add a department filter", configs, existing, _make_llm_config())

    assert len(captured) == 1
    content = captured[0].content
    assert "chart-0 (bar)" in content
    assert "filter-region" in content
    assert "add a department filter" in content


@pytest.mark.asyncio
async def test_multiple_filters_returned(monkeypatch):
    dept_filter = _filter("filter-dept")
    date_filter = _filter("filter-date", "range")
    output = ChartOutput(should_render=False, filters=[dept_filter, date_filter])

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_filter("add dept and date filters", [], [], _make_llm_config())

    assert len(result.new_filters) == 2
    assert {f.id for f in result.new_filters} == {"filter-dept", "filter-date"}


@pytest.mark.asyncio
async def test_filter_response_serializes_with_null_id_and_false_reanalysis(monkeypatch):
    """Serialized JSON must have id=null and reanalysis_triggered=false so the frontend can rely on them."""
    region_filter = _filter("filter-region")
    output = ChartOutput(should_render=False, filters=[region_filter])

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_filter("add a region filter", [], [], _make_llm_config())

    payload = result.model_dump(by_alias=True)
    assert payload["action"] == "filter"
    assert payload["id"] is None
    assert payload["reanalysis_triggered"] is False
    assert len(payload["newFilters"]) == 1
    assert payload["newFilters"][0]["id"] == "filter-region"
