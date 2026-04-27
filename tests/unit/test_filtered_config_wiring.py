"""Structural tests for filteredConfig computation and ChartCard prop threading."""

from pathlib import Path

CHART_JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return CHART_JSX_PATH.read_text()


def _component_body(name: str, next_name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    end = src.index(f"function {next_name}(", start)
    return src[start:end]


def _component_signature(name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    sig_end = src.index(") {", start) + 1
    return src[start:sig_end]


def _dashboard_body() -> str:
    return _component_body("Dashboard", "ChartJS")


def _chart_grid_body() -> str:
    return _component_body("ChartGrid", "EditModeToggle")


def _chart_card_body() -> str:
    return _component_body("ChartCard", "FilterBar")


def _chart_canvas_body() -> str:
    return _component_body("ChartCanvas", "DragHandle")


def _assert_in_order(text: str, *parts: str) -> None:
    pos = -1
    for part in parts:
        next_pos = text.index(part, pos + 1)
        assert next_pos > pos
        pos = next_pos


def test_use_memo_imported():
    assert "useMemo" in _source()


def test_dashboard_computes_filtered_configs_with_use_memo():
    body = _dashboard_body()
    assert "filteredConfigs" in body
    assert "useMemo(" in body


def test_dashboard_filtered_configs_calls_apply_filters():
    body = _dashboard_body()
    _assert_in_order(body, "filteredConfigs = useMemo(", "for (const chart of charts)", "applyFilters(")


def test_dashboard_filtered_configs_covers_all_charts():
    body = _dashboard_body()
    _assert_in_order(
        body, "for (const chart of charts)", "result[chart.id] = applyFilters(chart.config, chart.filteredBy || [],"
    )
    assert "chart.config" in body
    assert "chart.filteredBy || []" in body
    assert "result[chart.id]" in body
    assert "filterValues" in body
    assert "effectiveFilters" in body
    assert "applyFilters(" in body


def test_dashboard_filtered_configs_applies_filters_per_chart_assignment():
    body = _dashboard_body()
    assert (
        "result[chart.id] = applyFilters(chart.config, chart.filteredBy || [], filterValues, effectiveFilters);" in body
    )


def test_dashboard_filtered_configs_depends_on_charts_filter_values_filters():
    body = _dashboard_body()
    _assert_in_order(body, "filteredConfigs = useMemo(", "charts", "filterValues", "effectiveFilters")
    assert "[charts, filterValues, effectiveFilters]" in body


def test_dashboard_passes_filtered_configs_to_chart_grid():
    body = _dashboard_body()
    chart_grid_pos = body.index("ChartGrid")
    snippet = body[chart_grid_pos : chart_grid_pos + 500]
    assert "charts," in snippet
    assert "rows," in snippet
    assert "filteredConfigs," in snippet
    assert "editMode," in snippet
    assert "selectedChartIds," in snippet
    assert "onCardClick: handleCardClick" in snippet
    assert "onOpenAddDialog: handleOpenAddDialog" in snippet
    assert "onReorder: handleRowsReorder" in snippet
    assert body.index("filteredConfigs = useMemo(() => {") < chart_grid_pos


def test_chart_grid_accepts_filtered_configs_prop():
    assert "filteredConfigs" in _component_signature("ChartGrid")


def test_chart_grid_passes_filtered_config_to_chart_card():
    body = _chart_grid_body()
    assert "filteredConfig: filteredConfigs[chartId]" in body


def test_chart_card_accepts_filtered_config_prop():
    assert "filteredConfig" in _component_signature("ChartCard")


def test_chart_card_passes_filtered_config_to_chart_canvas():
    body = _chart_card_body()
    assert "ChartCanvas" in body
    assert "config: filteredConfig" in body


def test_chart_card_no_longer_uses_chart_config_directly():
    assert "config={chart.config}" not in _chart_card_body()


def test_chart_canvas_uses_use_effect():
    assert "useEffect(" in _chart_canvas_body()


def test_chart_canvas_use_effect_depends_on_config():
    body = _chart_canvas_body()
    _assert_in_order(body, "useEffect(() => {", "return () => {", "}, [config]")


def test_chart_canvas_cleanup_calls_destroy():
    body = _chart_canvas_body()
    cleanup = body[body.index("return () =>") :]
    assert ".destroy()" in cleanup


def test_chart_canvas_cleanup_guards_destroy_with_null_check():
    body = _chart_canvas_body()
    cleanup = body[body.index("return () =>") :]
    assert "chartRef.current" in cleanup


def test_chart_canvas_destroys_old_instance_before_creating_new():
    body = _chart_canvas_body()
    new_chart_pos = body.index("new window.Chart(")
    destroy_before = body[:new_chart_pos]
    assert ".destroy()" in destroy_before
