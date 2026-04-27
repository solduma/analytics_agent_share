"""Tests confirming row-based keying and ChartCanvas useEffect dependencies.

Key invariants required for drag-and-drop to preserve Chart.js instances:
1. ChartGrid must key row wrappers and chart containers by stable ids, not array indices.
2. ChartCanvas useEffect must depend only on [config] so the effect does not re-fire when the
   component is merely repositioned in the grid without a config change.
"""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _chart_grid_body() -> str:
    src = _source()
    start = src.index("function ChartGrid(")
    end = src.index("\nfunction EditModeToggle(", start)
    return src[start:end]


def _chart_canvas_body() -> str:
    src = _source()
    start = src.index("function ChartCanvas(")
    end = src.index("\nfunction DragHandle(", start)
    return src[start:end]


# ChartCard keying


def test_chart_grid_row_wrapper_keyed_by_row_id():
    body = _chart_grid_body()
    assert "key: row.id" in body or "<div key={row.id}" in body


def test_chart_grid_chart_container_keyed_by_chart_id():
    body = _chart_grid_body()
    assert "key: chartId" in body or "<div key={chartId}" in body


def test_chart_grid_not_keyed_by_generic_index_names():
    body = _chart_grid_body()
    assert "key={index}" not in body
    assert "key={i}" not in body
    assert "key={rowIdx}" not in body
    assert "key={colIdx}" not in body


# ChartCanvas useEffect dependency array


def test_chart_canvas_use_effect_dep_is_config_only():
    body = _chart_canvas_body()
    assert "[config]" in body, "useEffect must depend on [config] only so reorders do not recreate Chart.js instances"


def test_chart_canvas_use_effect_not_dep_on_chart_object():
    body = _chart_canvas_body()
    assert "[chart]" not in body
    assert "[chart.config]" not in body


def test_chart_canvas_destroys_on_cleanup():
    body = _chart_canvas_body()
    assert "chartRef.current.destroy()" in body, "cleanup function must always destroy the Chart.js instance"
