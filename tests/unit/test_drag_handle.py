"""Structural tests for the inline ChartCard drag handle."""

from pathlib import Path

CHART_JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return CHART_JSX_PATH.read_text()


def _drag_handle_body() -> str:
    src = _source()
    start = src.index("function DragHandle(")
    end = src.index("\nfunction RemoveButton(", start)
    return src[start:end]


def _chart_card_body() -> str:
    src = _source()
    start = src.index("function ChartCard(")
    end = src.index("function FilterBar(", start)
    body = src[start:end]
    assert "function FilterBar(" not in body
    assert "function ChartCard(" in body
    return body


def test_drag_handle_component_exists():
    assert "function DragHandle(" in _source()


def test_drag_handle_renders_braille_dots_icon():
    assert "⠿" in _drag_handle_body()


def test_drag_handle_opacity_controlled_by_visible_prop():
    body = _drag_handle_body()
    assert "visible" in body
    assert "opacity" in body
    assert "visible ? 1 : 0" in body


def test_drag_handle_has_grab_cursor():
    assert 'cursor: "grab"' in _drag_handle_body()


def test_drag_handle_has_opacity_transition():
    body = _drag_handle_body()
    assert "transition" in body
    assert "opacity" in body


def test_chart_card_tracks_hover_state():
    body = _chart_card_body()
    assert "cardHovered" in body
    assert "setCardHovered" in body


def test_chart_card_uses_mouse_enter_leave():
    body = _chart_card_body()
    assert "onMouseEnter" in body
    assert "onMouseLeave" in body


def test_drag_handle_placed_in_card_header():
    body = _chart_card_body()
    drag_pos = body.index("DragHandle")
    title_pos = body.index("chart.title")
    assert drag_pos < title_pos, f"expected DragHandle before chart.title, got {drag_pos=} {title_pos=}"


def test_drag_handle_visible_prop_bound_to_card_hovered():
    body = _chart_card_body()
    assert "visible: cardHovered" in body
