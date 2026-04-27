"""Structural tests for the DropdownFilter behaviour inside FilterBar (ChartJS.jsx)."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _filter_bar_body() -> str:
    src = _source()
    start = src.index("function FilterBar(")
    end = src.index("\nfunction applyFilters(", start)
    return src[start:end]


def test_filter_bar_renders_select_for_dropdown_type():
    body = _filter_bar_body()
    assert 'f.type === "dropdown"' in body
    assert '"select",' in body


def test_select_value_bound_to_filter_values():
    body = _filter_bar_body()
    assert "filterValues[f.id]" in body


def test_select_falls_back_to_filter_default():
    """When filterValues[id] is undefined the select falls back to f.default."""
    body = _filter_bar_body()
    assert "f.default" in body
    # nullish coalesce or || pattern must connect filterValues[f.id] and f.default
    assert "filterValues[f.id] ?? f.default" in body or "filterValues[f.id] || f.default" in body


def test_select_on_change_calls_on_filter_change():
    body = _filter_bar_body()
    assert "onFilterChange(f.id, e.target.value)" in body


def test_select_on_change_uses_event_target_value():
    body = _filter_bar_body()
    assert "e.target.value" in body


def test_options_rendered_from_filter_options_array():
    body = _filter_bar_body()
    assert "f.options" in body
    assert 'React.createElement("option"' in body


def test_options_keyed_by_option_value():
    body = _filter_bar_body()
    assert "key: opt" in body


def test_options_display_option_value_as_text():
    body = _filter_bar_body()
    assert "}, opt))" in body


def test_handle_filter_change_updates_filter_values_state():
    src = _source()
    dash_start = src.index("function Dashboard(")
    dash_end = src.index("function normalizeChartsFromProps(", dash_start)
    body = src[dash_start:dash_end]
    assert "handleFilterChange" in body
    assert "{ ...prev, [filterId]: value }" in body or "...prev" in body


def test_handle_filter_change_uses_functional_set_filter_values():
    src = _source()
    dash_start = src.index("function Dashboard(")
    dash_end = src.index("function normalizeChartsFromProps(", dash_start)
    body = src[dash_start:dash_end]
    hfc_pos = body.index("handleFilterChange")
    segment = body[hfc_pos : hfc_pos + 120]
    assert "setFilterValues(" in segment
    assert "prev" in segment
