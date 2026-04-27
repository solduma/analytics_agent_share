"""Structural tests for drag visual feedback in ChartGrid and ChartCard."""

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


# ChartCard — dragging style


def test_chart_card_accepts_is_dragging_prop():
    assert "isDragging" in _chart_card_body()


def test_chart_card_opacity_when_dragging():
    body = _chart_card_body()
    assert "isDragging ? 0.4 : 1" in body or ("isDragging" in body and "opacity" in body)


def test_chart_card_accepts_is_drop_target_prop():
    assert "isDropTarget" in _chart_card_body()


def test_chart_card_border_when_drop_target():
    body = _chart_card_body()
    assert "isDropTarget" in body
    assert 'border = "2px solid #e91e8c"' in body
    assert "boxShadow" in body


def test_chart_card_has_on_drag_end():
    assert "onDragEnd" in _chart_card_body()


# ChartGrid — state management


def test_chart_grid_tracks_dragged_id_state():
    body = _chart_grid_body()
    assert "draggedId" in body
    assert "setDraggedId" in body


def test_chart_grid_tracks_drop_target_id_state():
    body = _chart_grid_body()
    assert "dropTargetId" in body
    assert "setDropTargetId" in body


def test_chart_grid_drag_start_sets_state():
    body = _chart_grid_body()
    assert "setDraggedId(id)" in body


def test_chart_grid_drag_over_sets_drop_target():
    body = _chart_grid_body()
    assert "setDropTargetId(id)" in body


def test_chart_grid_drop_clears_states():
    body = _chart_grid_body()
    assert "setDraggedId(null)" in body
    assert "setDropTargetId(null)" in body


def test_chart_grid_drag_end_clears_states():
    body = _chart_grid_body()
    assert "handleDragEnd" in body


def test_chart_grid_passes_is_dragging_to_card():
    body = _chart_grid_body()
    assert "isDragging: draggedId === chartId" in body


def test_chart_grid_passes_is_drop_target_to_card():
    body = _chart_grid_body()
    assert "isDropTarget: dropTargetId === chartId" in body


def test_chart_grid_passes_on_drag_end_to_card():
    body = _chart_grid_body()
    assert "onDragEnd: handleDragEnd" in body
