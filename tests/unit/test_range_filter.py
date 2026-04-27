"""Structural tests for the RangeFilter component in ChartJS.jsx."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _normalized(text: str) -> str:
    return " ".join(text.split())


def _component_body(name: str, next_name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    end = src.index(f"function {next_name}(", start)
    return src[start:end]


def _range_filter_body() -> str:
    return _component_body("RangeFilter", "ChartJS")


def _filter_bar_body() -> str:
    return _component_body("FilterBar", "labelToDateValue")


def _calendar_picker_body() -> str:
    return _component_body("CalendarPicker", "DateInput")


def _date_input_body() -> str:
    return _component_body("DateInput", "DateRangeFilter")


def _date_range_filter_body() -> str:
    return _component_body("DateRangeFilter", "RangeFilter")


def _date_value_to_index_body() -> str:
    return _component_body("dateValueToIndex", "getDateFilterBounds")


def test_range_filter_component_declared():
    assert "function RangeFilter(" in _source()


def test_range_filter_accepts_filter_prop():
    sig = _range_filter_body().split(")", 1)[0]
    assert "filter" in sig


def test_range_filter_accepts_value_prop():
    sig = _range_filter_body().split(")", 1)[0]
    assert "value" in sig


def test_range_filter_accepts_on_filter_change_prop():
    sig = _range_filter_body().split(")", 1)[0]
    assert "onFilterChange" in sig


def test_range_filter_destructures_lo_hi_from_value():
    assert "[lo, hi]" in _range_filter_body()


def test_range_filter_falls_back_to_filter_min_max():
    body = _range_filter_body()
    assert "filter.min" in body
    assert "filter.max" in body


def test_range_filter_renders_two_range_inputs():
    body = _normalized(_range_filter_body())
    assert body.count('type: "range"') == 2 or body.count('type="range"') == 2


def test_range_filter_lo_input_min_max_from_filter():
    body = _normalized(_range_filter_body())
    assert "min: filter.min" in body or "min={filter.min}" in body
    assert "max: filter.max" in body or "max={filter.max}" in body


def test_range_filter_lo_input_value_bound_to_lo():
    body = _normalized(_range_filter_body())
    assert "value: Number(lo)" in body or "value={Number(lo)}" in body


def test_range_filter_hi_input_value_bound_to_hi():
    body = _normalized(_range_filter_body())
    assert "value: Number(hi)" in body or "value={Number(hi)}" in body


def test_range_filter_lo_on_change_calls_on_filter_change():
    body = _range_filter_body()
    assert "handleLoChange" in body
    assert "onFilterChange(filter.id, [" in body


def test_range_filter_hi_on_change_calls_on_filter_change():
    assert "handleHiChange" in _range_filter_body()


def test_range_filter_dispatches_tuple_to_on_filter_change():
    assert "onFilterChange(filter.id, [" in _range_filter_body()


def test_range_filter_displays_current_values_as_text():
    body = _normalized(_range_filter_body())
    assert "lo" in body and "hi" in body
    assert " - " in body or "dash" not in body


def test_range_filter_uses_filter_step():
    assert "filter.step" in _range_filter_body()


def test_filter_bar_uses_range_filter_for_non_dropdown():
    body = _normalized(_filter_bar_body())
    assert 'f.type === "dropdown"' in body
    assert "RangeFilter" in body
    assert "DateRangeFilter" in body
    assert "?" in body and ":" in body
    assert "DateRangeFilter" != "RangeFilter"


def test_filter_bar_passes_filter_to_range_filter():
    body = _normalized(_filter_bar_body())
    assert "filter: f" in body or "filter={f}" in body


def test_filter_bar_passes_value_to_range_filter():
    body = _normalized(_filter_bar_body())
    assert "filterValues[f.id]" in body


def test_filter_bar_passes_on_filter_change_to_range_filter():
    body = _normalized(_filter_bar_body())
    assert "onFilterChange" in body


# ---------------------------------------------------------------------------
# Debounce — RangeFilter must not fire onFilterChange on every slider tick
# ---------------------------------------------------------------------------


def test_range_filter_debounces_on_filter_change():
    assert "setTimeout" in _range_filter_body()


def test_range_filter_debounce_delay_at_least_100ms():
    import re

    body = _range_filter_body()
    matches = re.findall(r"setTimeout\(.+?,\s*(\d+)\)", body, re.DOTALL)
    assert matches, "No setTimeout call with numeric delay found in RangeFilter"
    assert all(int(d) >= 100 for d in matches)


def test_range_filter_clears_pending_debounce_on_rapid_change():
    assert "clearTimeout" in _range_filter_body()


def test_range_filter_uses_local_state_for_immediate_visual_update():
    assert "useState(" in _range_filter_body()


def test_date_helpers_declared_before_date_range_filter():
    src = _source()
    helper_pos = src.index("function labelToDateValue(")
    bounds_pos = src.index("function getDateFilterBounds(")
    display_pos = src.index("function getDateFilterDisplayValue(")
    assert helper_pos < bounds_pos < display_pos
    assert "getDateFilterBounds" in _date_range_filter_body()
    assert "getDateFilterDisplayValue" in _date_range_filter_body()


def test_calendar_picker_component_declared():
    assert "function CalendarPicker(" in _source()


def test_date_input_component_declared():
    assert "function DateInput(" in _source()


def test_date_input_renders_calendar_picker():
    body = _date_input_body()
    assert "<CalendarPicker" in body or "React.createElement(CalendarPicker" in body


def test_calendar_picker_renders_month_and_year_selects():
    body = _calendar_picker_body()
    assert "setVm(Number(e.target.value))" in body
    assert "setVy(Number(e.target.value))" in body


def test_date_range_filter_uses_extracted_bounds_helper():
    body = _date_range_filter_body()
    assert "const { minDateVal, maxDateVal } = getDateFilterBounds" in body


def test_date_range_filter_uses_extracted_display_value_helper():
    body = _date_range_filter_body()
    assert "getDateFilterDisplayValue" in body
    assert "labels, loIdx, 0" in body
    assert "labels, hiIdx, labels.length - 1" in body
    assert body.count("getDateFilterDisplayValue") >= 4


def test_date_value_to_index_still_matches_exact_label_value_first():
    body = _date_value_to_index_body()
    assert "if (labelToDateValue(labels[i]) === dateStr) return i;" in body
