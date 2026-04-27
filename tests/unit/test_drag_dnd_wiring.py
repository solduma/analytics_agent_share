"""Structural tests for HTML5 Drag and Drop wiring in ChartCard, ChartGrid, and Dashboard."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _chart_card_body() -> str:
    src = _source()
    start = src.index("function ChartCard(")
    end = src.index("\nfunction AddZone(", start)
    return src[start:end]


def _chart_grid_body() -> str:
    src = _source()
    start = src.index("function ChartGrid(")
    end = src.index("\nfunction EditModeToggle(", start)
    return src[start:end]


def _dashboard_body() -> str:
    src = _source()
    start = src.index("function Dashboard(")
    end = src.index("function normalizeChartsFromProps(", start)
    return src[start:end]


# ChartCard DnD attributes


def test_chart_card_has_draggable_attribute():
    assert "draggable" in _chart_card_body()


def test_chart_card_has_on_drag_start():
    assert "onDragStart" in _chart_card_body()


def test_chart_card_has_on_drag_over():
    assert "onDragOver" in _chart_card_body()


def test_chart_card_has_on_drop():
    assert "onDrop" in _chart_card_body()


def test_chart_card_drag_over_prevents_default():
    body = _chart_card_body()
    assert "e.preventDefault()" in body


def test_chart_card_drop_prevents_default():
    body = _chart_card_body()
    # two preventDefault calls: one in onDragOver, one in onDrop
    assert body.count("e.preventDefault()") >= 2


def test_chart_card_drag_start_passes_chart_id():
    body = _chart_card_body()
    assert "onDragStart(chart.id)" in body


def test_chart_card_drag_over_passes_chart_id():
    body = _chart_card_body()
    assert "onDragOver(chart.id)" in body


def test_chart_card_drop_passes_chart_id():
    body = _chart_card_body()
    assert "onDrop(chart.id)" in body


# ChartGrid drag state management


def test_chart_grid_uses_drag_id_ref():
    body = _chart_grid_body()
    assert "draggedIdRef" in body
    assert "useRef(null)" in body


def test_chart_grid_handle_drag_start_sets_ref():
    body = _chart_grid_body()
    assert "handleDragStart" in body
    assert "draggedIdRef.current = id" in body


def test_chart_grid_handle_drop_calls_on_reorder():
    body = _chart_grid_body()
    assert "handleDrop" in body
    assert "onReorder(" in body


def test_chart_grid_handle_drop_resets_ref():
    body = _chart_grid_body()
    assert "draggedIdRef.current = null" in body


def test_chart_grid_passes_dnd_handlers_to_card():
    body = _chart_grid_body()
    assert "onDragStart: handleDragStart" in body
    assert "onDragOver: handleDragOver" in body
    assert "onDrop: handleDrop" in body
    assert "onDragEnd: handleDragEnd" in body


def test_chart_grid_accepts_on_reorder_prop():
    body = _chart_grid_body()
    assert "onReorder" in body


# Dashboard wiring


def test_dashboard_has_handle_reorder():
    assert "handleRowsReorder" in _dashboard_body()
    assert "function handleRowsReorder(nextRows)" in _dashboard_body()


def test_dashboard_passes_on_reorder_to_chart_grid():
    body = _dashboard_body()
    assert "onReorder: handleRowsReorder" in body
