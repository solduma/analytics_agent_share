"""Verify the filter-change code path makes no network requests (pure client-side)."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _handle_filter_change_body() -> str:
    src = _source()
    start = src.index("function handleFilterChange(")
    end = src.index("function handleChartRemove(", start)
    return src[start:end]


def _range_filter_body() -> str:
    src = _source()
    start = src.index("function RangeFilter(")
    end = src.index("\nfunction FilterBar(", start)
    return src[start:end]


def _filter_bar_body() -> str:
    src = _source()
    start = src.index("function FilterBar(")
    end = src.index("\nfunction applyFilters(", start)
    return src[start:end]


def test_handle_filter_change_contains_no_fetch():
    body = _handle_filter_change_body()
    assert "fetch(" not in body
    assert "XMLHttpRequest" not in body


def test_handle_filter_change_only_calls_set_filter_values():
    body = _handle_filter_change_body()
    assert "setFilterValues(" in body
    # Should contain exactly one statement: setFilterValues(...)
    # No async, no await, no promise chains
    assert "async" not in body
    assert "await" not in body
    assert "then(" not in body


def test_range_filter_on_change_contains_no_fetch():
    body = _range_filter_body()
    assert "fetch(" not in body
    assert "XMLHttpRequest" not in body


def test_filter_bar_on_change_contains_no_fetch():
    body = _filter_bar_body()
    assert "fetch(" not in body
    assert "XMLHttpRequest" not in body


def test_filter_bar_on_change_is_not_async():
    """OnChange handlers in FilterBar/RangeFilter must be synchronous."""
    body = _filter_bar_body()
    # onChange inline handlers must not be async arrow functions
    assert "async (e)" not in body
    assert "async () =>" not in body


def test_filter_change_path_updates_local_state_only():
    body = _handle_filter_change_body()
    assert "setFilterValues((prev) => ({ ...prev, [filterId]: value }))" in body
    assert "fetch(" not in body
    assert "XMLHttpRequest" not in body
    assert "setCharts(" not in body
    assert "setRows(" not in body
    assert "setFilters(" not in body
    assert "setAddDialogPosition(" not in body
    assert "await" not in body
    assert "async" not in body
    assert "then(" not in body
    assert "catch(" not in body
