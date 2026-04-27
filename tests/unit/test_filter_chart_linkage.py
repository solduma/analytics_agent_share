"""Tests for per-filter chart-ID matching and the UI's per-filter filteredBy wiring."""

from pathlib import Path

from analytics_agent_api.main import _chart_label_summary, _match_chart_ids  # type: ignore[attr-defined]
from analytics_agent_core.state import ChartConfigEntry, FilterDefinition

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


# ── backend: _match_chart_ids ────────────────────────────────────────────────


def _bar_chart(chart_id: str, labels: list[str]) -> ChartConfigEntry:
    return ChartConfigEntry(
        id=chart_id,
        config={"type": "bar", "data": {"labels": labels, "datasets": [{"data": [1, 2, 3]}]}},
    )


def test_match_links_filter_to_chart_whose_labels_overlap_options():
    month_filter = FilterDefinition(
        id="filter-month",
        type="dropdown",
        label="Month",
        dimension="month",
        options=["All", "Jan", "Feb", "Mar"],
    )
    bar = _bar_chart("chart-0", ["Jan", "Feb", "Mar"])
    pie = ChartConfigEntry(
        id="chart-1",
        config={"type": "pie", "data": {"labels": ["Product A", "Product B"], "datasets": [{"data": [60, 40]}]}},
    )

    result = _match_chart_ids(month_filter, [bar, pie])

    assert result == ["chart-0"]


def test_match_links_product_filter_to_pie_not_bar():
    product_filter = FilterDefinition(
        id="filter-product",
        type="dropdown",
        label="Product",
        dimension="product",
        options=["All", "Product A", "Product B"],
    )
    bar = _bar_chart("chart-0", ["Jan", "Feb", "Mar"])
    pie = ChartConfigEntry(
        id="chart-1",
        config={"type": "pie", "data": {"labels": ["Product A", "Product B"], "datasets": [{"data": [60, 40]}]}},
    )

    result = _match_chart_ids(product_filter, [bar, pie])

    assert result == ["chart-1"]


def test_match_is_case_insensitive():
    """LLM may produce 'january' while chart label is 'January' — must still match."""
    month_filter = FilterDefinition(
        id="filter-month",
        type="dropdown",
        label="Month",
        dimension="month",
        options=["All", "january", "february", "march"],
    )
    bar = _bar_chart("chart-0", ["January", "February", "March"])
    pie = ChartConfigEntry(
        id="chart-1",
        config={"type": "pie", "data": {"labels": ["Product A", "Product B"], "datasets": [{"data": [60, 40]}]}},
    )

    result = _match_chart_ids(month_filter, [bar, pie])

    assert result == ["chart-0"]


def test_match_falls_back_to_all_charts_when_no_options():
    f = FilterDefinition(id="filter-x", type="dropdown", label="X", dimension="x")
    charts = [_bar_chart("chart-0", ["a"]), _bar_chart("chart-1", ["b"])]
    result = _match_chart_ids(f, charts)
    assert result == ["chart-0", "chart-1"]


def test_match_falls_back_to_all_charts_when_no_label_overlap():
    f = FilterDefinition(id="filter-x", type="dropdown", label="X", dimension="x", options=["All", "unknown-value"])
    charts = [_bar_chart("chart-0", ["Jan"]), _bar_chart("chart-1", ["Feb"])]
    result = _match_chart_ids(f, charts)
    assert result == ["chart-0", "chart-1"]


def test_match_falls_back_to_all_charts_when_no_chart_has_labels():
    f = FilterDefinition(id="filter-x", type="dropdown", label="X", dimension="x", options=["All", "unknown-value"])
    charts = [
        ChartConfigEntry(id="chart-0", config={"type": "bar", "data": {}}),
        ChartConfigEntry(id="chart-1", config={"type": "bar", "data": {}}),
    ]
    result = _match_chart_ids(f, charts)
    assert result == ["chart-0", "chart-1"]


def test_match_excludes_all_sentinel_from_comparison():
    f = FilterDefinition(id="filter-m", type="dropdown", label="M", dimension="m", options=["All", "Jan"])
    charts = [_bar_chart("chart-0", ["Jan", "Feb"]), _bar_chart("chart-1", ["All", "Feb"])]
    result = _match_chart_ids(f, charts)
    assert "chart-0" in result
    assert "chart-1" not in result


# ── backend: _chart_label_summary ────────────────────────────────────────────


def test_chart_label_summary_includes_chart_id_type_and_labels():
    configs = [
        _bar_chart("chart-0", ["Jan", "Feb", "Mar"]),
        ChartConfigEntry(
            id="chart-1",
            config={"type": "pie", "data": {"labels": ["Product A", "Product B"], "datasets": []}},
        ),
    ]
    summary = _chart_label_summary(configs)
    assert "chart-0" in summary
    assert "bar" in summary
    assert "Jan" in summary
    assert "chart-1" in summary
    assert "pie" in summary
    assert "Product A" in summary


def test_chart_label_summary_truncates_long_label_lists():
    labels = [f"item-{i}" for i in range(30)]
    configs = [_bar_chart("chart-0", labels)]
    summary = _chart_label_summary(configs)
    assert "30 total" in summary


# ── frontend: per-filter chartIds wiring ────────────────────────────────────


def _jsx_filter_action_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index('if (data.action === "filter")')
    end = src.index("\n      setReanalysisTriggered", start)
    return src[start:end]


def _jsx_derive_filter_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function deriveFilterDefinition(")
    end = src.index("\nfunction Dashboard(", start)
    return src[start:end]


def _jsx_get_initial_filter_values_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function getInitialFilterValues(")
    end = src.index("\nfunction clampFilterValues(", start)
    return src[start:end]


def _jsx_clamp_filter_values_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function clampFilterValues(")
    end = src.index("\nfunction Dashboard(", start)
    return src[start:end]


def test_ui_uses_per_filter_chart_ids():
    body = _jsx_filter_action_body()
    assert "f.chartIds" in body


def test_ui_falls_back_to_global_chart_ids():
    body = _jsx_filter_action_body()
    assert "fallbackChartIds" in body
    assert "data.chartIds" in body


def test_ui_no_longer_uses_single_linked_chart_ids_set():
    body = _jsx_filter_action_body()
    assert "linkedChartIds" not in body


def test_ui_filter_wiring_uses_per_filter_includes_check():
    body = _jsx_filter_action_body()
    assert "ids.includes(c.id)" in body


def test_derive_filter_definition_guards_scalar_labels_with_existing_options():
    body = _jsx_derive_filter_body()
    assert "existingOptSet" in body
    assert "labelsRelevant" in body


def test_derive_filter_definition_case_insensitive_option_check():
    body = _jsx_derive_filter_body()
    assert ".toLowerCase()" in body


def test_get_initial_filter_values_uses_derived_filters():
    body = _jsx_get_initial_filter_values_body()
    assert "filters.map((filter) => deriveFilterDefinition(filter, charts))" in body


def test_get_initial_filter_values_initializes_range_from_min_max():
    body = _jsx_get_initial_filter_values_body()
    assert 'f.type === "range" ? [f.min, f.max]' in body


def test_get_initial_filter_values_falls_back_to_first_option_or_default():
    body = _jsx_get_initial_filter_values_body()
    assert "(f.options || [])[0] ?? f.default" in body


def test_clamp_filter_values_adds_missing_filter_value_entries():
    body = _jsx_clamp_filter_values_body()
    assert "if (next[f.id] === undefined)" in body or "if (next[f.id] === void 0)" in body


def test_clamp_filter_values_resets_invalid_dropdown_selection():
    body = _jsx_clamp_filter_values_body()
    assert 'f.type === "dropdown"' in body
    assert "!(f.options || []).includes(next[f.id])" in body


def test_clamp_filter_values_prefers_first_option_before_default_for_invalid_dropdowns():
    body = _jsx_clamp_filter_values_body()
    assert "next[f.id] = (f.options || [])[0] ?? f.default;" in body


def test_clamp_filter_values_prefers_first_option_before_default_for_missing_values():
    body = _jsx_clamp_filter_values_body()
    assert 'next[f.id] = f.type === "range" ? [f.min, f.max] : (f.options || [])[0] ?? f.default;' in body


def test_derived_dropdown_options_keep_all_as_first_option_for_frontend_fallbacks():
    body = _jsx_derive_filter_body()
    assert 'return { ...filter, options: ["All", ...unique] };' in body


def test_backend_filter_matching_falls_back_to_all_chart_ids_when_no_overlap():
    body = _jsx_filter_action_body()
    assert "const fallbackChartIds = data.chartIds || [];" in body
    assert "const ids = f.chartIds && f.chartIds.length > 0 ? f.chartIds : fallbackChartIds;" in body


def test_frontend_filter_action_uses_backend_chart_ids_fallback_when_filter_has_no_chart_ids():
    body = _jsx_filter_action_body()
    assert "const fallbackChartIds = data.chartIds || [];" in body
    assert "f.chartIds && f.chartIds.length > 0 ? f.chartIds : fallbackChartIds" in body


def test_clamp_filter_values_clamps_range_values():
    body = _jsx_clamp_filter_values_body()
    assert 'f.type === "range" && Array.isArray(next[f.id])' in body
    assert "Math.max(f.min, Math.min(lo, f.max))" in body
    assert "Math.max(f.min, Math.min(hi, f.max))" in body


def test_dashboard_uses_extracted_filter_value_helpers():
    src = JSX_PATH.read_text()
    start = src.index("function Dashboard(")
    end = src.index("\nfunction ChartJS(", start)
    body = src[start:end]
    assert "useState(() => getInitialFilterValues(initialFilters, initialCharts))" in body
    assert "setFilterValues((prev) => clampFilterValues(prev, effectiveFilters))" in body
