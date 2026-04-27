"""Focused source-contract tests for extracted ChartJS helper boundaries."""

from pathlib import Path

FRONTEND_CHARTJS_ENTRY_PATH = Path(__file__).parents[2] / "packages/ui/frontend/src/chartjs/entry/ChartJS.jsx"


def _source() -> str:
    return FRONTEND_CHARTJS_ENTRY_PATH.read_text()


def _component_body(name: str, next_name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    end = src.index(f"function {next_name}(", start)
    return src[start:end]


def test_apply_filters_has_dedicated_helper_boundary():
    body = _component_body("applyFilters", "deriveFilterDefinition")
    assert "function applyFilters(config, filteredBy, filterValues, filters)" in body
    assert "const activeFilters = filters.filter((f) => filteredBy.includes(f.id));" in body
    assert (
        "const keepIndices = Array.from({ length: refLen }, (_, i) => i).filter((i) => keepPoint(sampleData[i] ?? null, i));"
        in body
    )


def test_derive_filter_definition_has_dedicated_helper_boundary():
    body = _component_body("deriveFilterDefinition", "getInitialFilterValues")
    assert "function deriveFilterDefinition(filter, charts)" in body
    assert "const linked = charts.filter((c) => (c.filteredBy || []).includes(filter.id));" in body
    assert 'return { ...filter, options: ["All", ...unique] };' in body
    assert "return { ...filter, min: 0, max: ordered.length - 1, step: 1, indexLabels: ordered };" in body


def test_get_initial_filter_values_has_dedicated_helper_boundary():
    body = _component_body("getInitialFilterValues", "clampFilterValues")
    assert "function getInitialFilterValues(filters, charts)" in body
    assert "filters.map((filter) => deriveFilterDefinition(filter, charts))" in body
    assert 'init[f.id] = f.type === "range" ? [f.min, f.max] : (f.options || [])[0] ?? f.default;' in body


def test_clamp_filter_values_has_dedicated_helper_boundary():
    body = _component_body("clampFilterValues", "Dashboard")
    assert "function clampFilterValues(prev, effectiveFilters)" in body
    assert "if (next[f.id] === undefined)" in body
    assert "!(f.options || []).includes(next[f.id])" in body
    assert "next[f.id] = [clo, chi];" in body


def test_flip_helper_functions_are_grouped_together():
    src = _source()
    order_key_pos = src.index("function getChartOrderKey(rows)")
    capture_pos = src.index("function captureFlipPositions(cardRefs)")
    apply_pos = src.index("function applyFlipAnimation(cardRefs, prevRects)")
    hook_pos = src.index("function useFlipAnimation(cardRefs, chartOrderKey)")
    dashboard_pos = src.index("function Dashboard(")
    assert order_key_pos < capture_pos < apply_pos < hook_pos < dashboard_pos


def test_date_helper_functions_stay_grouped_before_dashboard():
    src = _source()
    label_pos = src.index("function labelToDateValue(label)")
    index_pos = src.index("function dateValueToIndex(dateStr, labels)")
    bounds_pos = src.index("function getDateFilterBounds(labels)")
    display_pos = src.index("function getDateFilterDisplayValue(labels, index, fallbackIndex)")
    dashboard_pos = src.index("function Dashboard(")
    assert label_pos < index_pos < bounds_pos < display_pos < dashboard_pos


def test_chartjs_entry_uses_named_export_block_for_helper_surface():
    body = _source()
    assert "export {" in body
    assert "applyFilters," in body
    assert "deriveFilterDefinition," in body
    assert "useFlipAnimation," in body
    assert "ChartJS as default," in body
