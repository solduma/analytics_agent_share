"""Unit tests for the add-chart path (_run_add_chart)."""

import pytest
from analytics_agent_api.main import _run_add_chart
from analytics_agent_core.state import ChartConfigEntry, FilterDefinition, LLMConfig
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini")


def _entry(chart_id: str, chart_type: str = "bar") -> ChartConfigEntry:
    return ChartConfigEntry(id=chart_id, config={"type": chart_type, "data": {}})


def _filter(fid: str) -> FilterDefinition:
    return FilterDefinition(id=fid, type="dropdown", label=fid, dimension=fid)


class _MockTask:
    def get(self, timeout=None):
        return "analysis complete"


@pytest.mark.asyncio
async def test_add_chart_returns_add_response_with_opaque_id(monkeypatch):
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Scatter Revenue vs Return", config={"type": "scatter", "data": {}})],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add a scatter plot", [_entry("chart-0")], [], _make_llm_config())

    assert result.action == "add"
    assert result.title == "Scatter Revenue vs Return"
    assert result.config["type"] == "scatter"
    assert result.reanalysis_triggered is False

    # ID is an 8-char opaque string (short UUID hex)
    assert isinstance(result.id, str)
    assert len(result.id) == 8


@pytest.mark.asyncio
async def test_add_chart_id_is_valid_hex_format(monkeypatch):
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="T", config={"type": "bar", "data": {}})],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add chart A", [], [], _make_llm_config())

    assert isinstance(result.id, str)
    assert len(result.id) == 8
    assert all(c in "0123456789abcdef" for c in result.id)


@pytest.mark.asyncio
async def test_add_chart_each_call_produces_unique_id(monkeypatch):
    """Verify that successive add-chart calls produce distinct IDs (secrets.token_hex(4))."""
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="T", config={"type": "bar", "data": {}})],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    results = [await _run_add_chart("add chart", [], [], _make_llm_config()) for _ in range(5)]
    ids = [r.id for r in results]
    assert len(set(ids)) == len(ids), f"Expected unique IDs across calls, got duplicates: {ids}"


@pytest.mark.asyncio
async def test_add_chart_context_includes_full_chart_configs_and_filters(monkeypatch):
    """Full JSON configs of all existing charts (and filter definitions) must appear in the LLM context."""
    captured: list = []

    async def _capture(msgs, llm_config):
        captured.extend(msgs)
        return ChartOutput(should_render=False)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _capture)

    configs = [_entry("chart-0", "bar"), _entry("chart-1", "pie")]
    filters = [_filter("filter-region")]
    await _run_add_chart("add a scatter plot", configs, filters, _make_llm_config())

    assert len(captured) == 1
    content = captured[0].content
    # Full configs: both chart IDs and their types must appear in the JSON payload
    assert '"chart-0"' in content
    assert '"chart-1"' in content
    assert '"bar"' in content
    assert '"pie"' in content
    # Full filter definition: filter ID must appear
    assert "filter-region" in content
    # Instruction must be included
    assert "add a scatter plot" in content


@pytest.mark.asyncio
async def test_add_chart_carries_filtered_by_and_new_filters(monkeypatch):
    new_filter = FilterDefinition(id="filter-dept", type="dropdown", label="Dept", dimension="dept")
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Dept Chart", config={"type": "bar", "data": {}}, filtered_by=["filter-dept"])],
        filters=[new_filter],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add a dept chart", [], [], _make_llm_config())

    assert result.filtered_by == ["filter-dept"]
    assert len(result.new_filters) == 1
    assert result.new_filters[0].id == "filter-dept"


@pytest.mark.asyncio
async def test_add_chart_dispatches_celery_on_needs_reanalysis(monkeypatch):
    reanalysis_output = ChartOutput(
        should_render=True, needs_reanalysis=True, charts=[ChartItem(title="T", config={"type": "bar", "data": {}})]
    )
    final_output = ChartOutput(
        should_render=True, charts=[ChartItem(title="Post-analysis Chart", config={"type": "line", "data": {}})]
    )
    call_count = 0

    async def _two_phase(msgs, llm_config):
        nonlocal call_count
        call_count += 1
        return reanalysis_output if call_count == 1 else final_output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _two_phase)
    monkeypatch.setattr("analytics_agent_api.main.run_agent_task.delay", lambda _: _MockTask())

    result = await _run_add_chart("add complex chart", [], [], _make_llm_config())

    assert result.reanalysis_triggered is True
    assert result.config["type"] == "line"
    assert len(result.id) == 8


@pytest.mark.asyncio
async def test_add_chart_reanalysis_celery_message_includes_dashboard_context(monkeypatch):
    """Celery message for re-analysis must include the instruction and existing dashboard context."""
    reanalysis_output = ChartOutput(
        should_render=True, needs_reanalysis=True, charts=[ChartItem(title="T", config={"type": "bar", "data": {}})]
    )
    final_output = ChartOutput(
        should_render=True, charts=[ChartItem(title="Result", config={"type": "line", "data": {}})]
    )
    call_count = 0
    captured_celery_messages: list = []

    async def _two_phase(msgs, llm_config):
        nonlocal call_count
        call_count += 1
        return reanalysis_output if call_count == 1 else final_output

    def _capture_delay(messages):
        captured_celery_messages.extend(messages)
        return _MockTask()

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _two_phase)
    monkeypatch.setattr("analytics_agent_api.main.run_agent_task.delay", _capture_delay)

    configs = [_entry("chart-0", "bar")]
    await _run_add_chart("add complex chart", configs, [], _make_llm_config())

    assert len(captured_celery_messages) == 1
    content = captured_celery_messages[0]["content"]
    assert "add complex chart" in content
    assert "chart-0" in content  # dashboard context included


@pytest.mark.asyncio
async def test_add_chart_auto_populates_stub_for_unrecognised_filter_id(monkeypatch):
    """FilteredBy IDs not in existing filters and not in output.filters get stub FilterDefinitions in newFilters."""
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Chart", config={"type": "bar", "data": {}}, filtered_by=["filter-unknown"])],
        # generator did NOT provide a definition for filter-unknown
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add a chart", [], [], _make_llm_config())

    assert len(result.new_filters) == 1
    stub = result.new_filters[0]
    assert stub.id == "filter-unknown"
    assert stub.type == "dropdown"
    assert stub.dimension == "unknown"


@pytest.mark.asyncio
async def test_add_chart_no_stub_when_filter_already_on_dashboard(monkeypatch):
    """No stub is created for a filteredBy ID that already exists in the dashboard's filters."""
    existing = FilterDefinition(id="filter-region", type="dropdown", label="Region", dimension="region")
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Chart", config={"type": "bar", "data": {}}, filtered_by=["filter-region"])],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add a chart", [], [existing], _make_llm_config())

    assert result.new_filters == []


@pytest.mark.asyncio
async def test_add_chart_no_extra_stub_when_filter_in_generator_output(monkeypatch):
    """Generator-provided filter is returned as-is; no additional stub is created for the same ID."""
    gen_filter = FilterDefinition(id="filter-dept", type="dropdown", label="Dept", dimension="dept")
    output = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Chart", config={"type": "bar", "data": {}}, filtered_by=["filter-dept"])],
        filters=[gen_filter],
    )

    async def _mock_generate(msgs, llm_config):
        return output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _mock_generate)

    result = await _run_add_chart("add a chart", [], [], _make_llm_config())

    assert len(result.new_filters) == 1
    assert result.new_filters[0].id == "filter-dept"


@pytest.mark.asyncio
async def test_add_chart_reanalysis_second_generate_includes_dashboard_context(monkeypatch):
    """Second generate_chart_config call (post-reanalysis) must include existing charts and filters."""
    reanalysis_output = ChartOutput(
        should_render=True, needs_reanalysis=True, charts=[ChartItem(title="T", config={"type": "bar", "data": {}})]
    )
    final_output = ChartOutput(
        should_render=True, charts=[ChartItem(title="Result", config={"type": "scatter", "data": {}})]
    )
    call_count = 0
    second_call_msgs: list = []

    async def _two_phase(msgs, llm_config):
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            second_call_msgs.extend(msgs)
        return reanalysis_output if call_count == 1 else final_output

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _two_phase)
    monkeypatch.setattr("analytics_agent_api.main.run_agent_task.delay", lambda _: _MockTask())

    configs = [_entry("chart-0", "pie")]
    filters = [_filter("filter-region")]
    await _run_add_chart("add scatter", configs, filters, _make_llm_config())

    assert second_call_msgs, "Second generate_chart_config was not called"
    content = second_call_msgs[0].content
    assert "analysis complete" in content  # analysis result included
    assert "chart-0" in content  # existing charts included
    assert "filter-region" in content  # existing filters included
    assert "add scatter" in content  # instruction included
