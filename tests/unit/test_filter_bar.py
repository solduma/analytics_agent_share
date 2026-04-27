"""Structural tests for inline FilterBar component and Dashboard wiring."""

from pathlib import Path

CHART_JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return CHART_JSX_PATH.read_text()


def _filter_bar_sig() -> str:
    src = _source()
    start = src.index("function FilterBar(")
    return src[start : start + 220]


def _filter_bar_body() -> str:
    src = _source()
    start = src.index("function FilterBar(")
    end = src.index("function EditModeToggle(", start)
    return src[start:end]


def _dashboard_body() -> str:
    src = _source()
    start = src.index("function Dashboard(")
    end = src.index("function ChartJS(", start)
    return src[start:end]


def test_filter_bar_component_declared():
    assert "function FilterBar(" in _source()


def test_filter_bar_accepts_filters_prop():
    assert "filters" in _filter_bar_sig()


def test_filter_bar_accepts_filter_values_prop():
    assert "filterValues" in _filter_bar_sig()


def test_filter_bar_accepts_on_filter_change_prop():
    assert "onFilterChange" in _filter_bar_sig()


def test_filter_bar_renders_flex_container():
    body = _filter_bar_body()
    assert "display:" in body
    assert "flex" in body


def test_filter_bar_maps_over_filters():
    assert "filters.map(" in _filter_bar_body()


def test_filter_bar_keyed_by_filter_id():
    body = _filter_bar_body()
    assert "key:" in body
    assert "f.id" in body


def test_filter_bar_renders_filter_label():
    assert "f.label" in _filter_bar_body()


def test_dashboard_renders_filter_bar_when_filters_present():
    body = _dashboard_body()
    assert "effectiveFilters.length > 0" in body
    assert "FilterBar" in body


def test_filter_bar_absent_when_filters_empty():
    body = _dashboard_body()
    gate_pos = body.index("effectiveFilters.length > 0")
    filter_bar_pos = body.index("FilterBar", gate_pos)
    assert filter_bar_pos > gate_pos


def test_filter_bar_rendered_above_chart_grid():
    body = _dashboard_body()
    assert body.index("FilterBar") < body.index("ChartGrid")


def test_filter_bar_receives_filters_prop():
    body = _dashboard_body()
    assert "filters: effectiveFilters" in body


def test_filter_bar_receives_filter_values_prop():
    body = _dashboard_body()
    assert "filterValues" in body


def test_filter_bar_receives_on_filter_change_prop():
    body = _dashboard_body()
    assert "onFilterChange: handleFilterChange" in body


def test_dashboard_has_handle_filter_change():
    body = _dashboard_body()
    assert "handleFilterChange" in body
    assert "setFilterValues" in body


def test_dashboard_filter_values_initialized_from_initial_filters():
    body = _dashboard_body()
    assert "initialFilters" in body
    assert "getInitialFilterValues(initialFilters, initialCharts)" in body


def test_dashboard_filter_values_state_is_readable():
    assert "const [filterValues, setFilterValues]" in _dashboard_body()


def test_dashboard_still_owns_filter_and_layout_orchestration():
    body = _dashboard_body()
    for marker in (
        "const [rows, setRows]",
        "const [filters, setFilters]",
        "const [filterValues, setFilterValues]",
        "const effectiveFilters = useMemo(",
        "const filteredConfigs = useMemo(() => {",
        "function handleFilterChange(filterId, value)",
        "function handleChartRemove(id)",
        "function handleRowsReorder(nextRows)",
        "function handleOpenAddDialog(position)",
        "function handleAddFromDialog(chart, position)",
        "function handleRemoveFilter(filterId)",
    ):
        assert marker in body
