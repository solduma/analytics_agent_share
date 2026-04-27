"""Tests for Epic 6.5 — Hover-to-Add-Chart Gesture.

Verifies AddZone (thin strip → 36px on hover, + icon) and AddChartDialog
(floating modal, POSTs to /chart/action, splices chart at position).
"""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _find_function_start(name: str) -> int:
    return _source().index(f"function {name}(")


def _find_next_function_start(src: str, start: int) -> int:
    marker = "\nfunction "
    end = src.find(marker, start + 1)
    return len(src) if end == -1 else end


def _component_body(name: str) -> str:
    src = _source()
    start = _find_function_start(name)
    end = _find_next_function_start(src, start)
    return src[start:end]


def _component_signature(name: str) -> str:
    src = _source()
    start = _find_function_start(name)
    sig_end = src.index(") {", start) + 1
    return src[start:sig_end]


def _chart_grid_invocation() -> str:
    body = _dashboard_body()
    start = body.index("ChartGrid")
    end = body.index("ElementWideChat", start)
    return body[start:end]


def _add_dialog_render_invocation() -> str:
    body = _dashboard_body()
    gate = body.index("addDialogPosition !== null &&")
    return body[gate:]


def _add_dialog_input_snippet() -> str:
    body = _add_dialog_body()
    start = body.index('"input"')
    end = body.index("error &&", start)
    return body[start:end]


def _empty_rows_return() -> str:
    body = _chart_grid_body()
    start = body.index("if (!rows || rows.length === 0)")
    return_start = body.index('return /* @__PURE__ */ React.createElement("div"', start)
    return body[return_start:]


def _has_empty_rows_branch() -> bool:
    return "if (!rows || rows.length === 0)" in _chart_grid_body()


def _assert_contains(text: str, *parts: str) -> None:
    for part in parts:
        assert part in text


def _assert_before(text: str, first: str, second: str) -> None:
    assert text.index(first) < text.index(second)


def _assert_in_order(text: str, *parts: str) -> None:
    pos = -1
    for part in parts:
        next_pos = text.index(part, pos + 1)
        assert next_pos > pos
        pos = next_pos


def _assert_not_near(text: str, needle: str, forbidden: str, width: int = 120) -> None:
    pos = text.index(needle)
    window = text[max(0, pos - width) : pos]
    assert forbidden not in window


def _assert_signature_has_prop(name: str, prop_name: str) -> None:
    assert prop_name in _component_signature(name)


def _assert_empty_rows_render_has_add_zone() -> None:
    empty_return = _empty_rows_return()
    _assert_contains(empty_return, "React.createElement(AddZone", "rowIndex: 0", "onOpenAddDialog")
    assert _has_empty_rows_branch()


def _assert_add_dialog_not_edit_mode_gated() -> None:
    render = _add_dialog_render_invocation()
    _assert_contains(render, "addDialogPosition !== null &&", "AddChartDialog")
    gate_end = render.index("AddChartDialog")
    assert "editMode &&" not in render[:gate_end]


def _assert_chart_grid_call_opens_add_dialog() -> None:
    call = _chart_grid_invocation()
    _assert_contains(call, "ChartGrid", "onOpenAddDialog: handleOpenAddDialog")
    _assert_before(call, "onReorder: handleRowsReorder", "onOpenAddDialog: handleOpenAddDialog")


def _assert_add_chart_dialog_has_input_controls() -> None:
    snippet = _add_dialog_input_snippet()
    _assert_contains(snippet, '"input"', "value: instruction", "onChange", "placeholder:", "disabled: loading")


def _assert_add_zone_not_edit_mode_gated() -> None:
    _assert_not_near(_chart_grid_body(), "React.createElement(AddZone", "editMode &&", width=80)


def _assert_add_zone_positions_wrap_rows() -> None:
    body = _chart_grid_body()
    _assert_before(body, "React.createElement(AddZone", "rows.map((row, rowIdx) =>")
    assert body.rindex("React.createElement(AddZone") > body.index("rows.map((row, rowIdx) =>")


def _assert_dashboard_sets_add_dialog_position() -> None:
    body = _dashboard_body()
    _assert_contains(body, "handleOpenAddDialog", "setAddDialogPosition(position)")


def _assert_dashboard_splices_rows_on_add() -> None:
    body = _dashboard_body()
    _assert_in_order(
        body,
        "function handleAddFromDialog(chart, position)",
        "const nextRow = { id: `row-${chart.id}`, chartIds: [chart.id] };",
        "if (!position) return [...prev, nextRow];",
        'if (position.type === "new-row")',
        "const insertAt = Math.max(0, Math.min(position.rowIndex, prev.length));",
        "return [...prev.slice(0, insertAt), nextRow, ...prev.slice(insertAt)];",
        'if (position.type === "in-row")',
        "if (row.id !== position.rowId) return row;",
        "const insertAt = Math.max(0, Math.min(position.colIndex, row.chartIds.length));",
        "chartIds: [",
        "return [...prev, nextRow];",
    )
    assert "setCharts((prev) => [...prev, chart]);" in body
    assert "setAddDialogPosition(null);" in body


def _assert_add_zone_click_opens_dialog() -> None:
    body = _add_zone_body()
    _assert_in_order(body, "onClick", "onOpenAddDialog", "position")


def _assert_add_chart_dialog_posts_action() -> None:
    body = _add_dialog_body()
    _assert_contains(body, "/chart/action", '"POST"')


def _assert_add_chart_dialog_closes_after_add() -> None:
    body = _add_dialog_body()
    _assert_in_order(body, 'if (data.action === "add")', "onAdd(data, position)", "onClose()")


def _assert_add_chart_dialog_handles_filter_actions() -> None:
    body = _source()
    filter_pos = body.index('if (data.action === "filter")')
    reset_pos = body.index('setInstruction("")', filter_pos)
    branch = body[filter_pos:reset_pos]
    _assert_in_order(branch, 'if (data.action === "filter")', "const newFilters = data.newFilters || []")
    assert "const fallbackChartIds = data.chartIds || []" in branch
    assert "setFilters((prev) => {" in branch
    assert "setFilterValues((prev) => {" in branch
    assert "setCharts(" in branch
    assert 'setInstruction("")' in body[filter_pos : reset_pos + 30]


def _assert_add_chart_dialog_backdrop_dismissable() -> None:
    assert "e.target === e.currentTarget" in _add_dialog_body()


def _assert_add_chart_dialog_fixed_overlay() -> None:
    body = _add_dialog_body()
    assert 'position: "fixed"' in body
    assert "inset: 0" in body or 'inset: "0"' in body or "inset:" in body


def _assert_add_zone_hover_behavior() -> None:
    body = _add_zone_body()
    _assert_contains(body, '"10px"', '"36px"', "hovered ? ", "hovered", "+", "onMouseEnter", "onMouseLeave")
    assert "hovered &&" in body or "{hovered &&" in body


def _assert_add_chart_dialog_declared() -> None:
    assert "function AddChartDialog(" in _source()


def _assert_add_zone_declared() -> None:
    assert "function AddZone(" in _source()


def _assert_dashboard_has_add_dialog_state() -> None:
    body = _dashboard_body()
    _assert_contains(body, "addDialogPosition", "setAddDialogPosition")


def _add_zone_body() -> str:
    return _component_body("AddZone")


def _add_dialog_body() -> str:
    return _component_body("AddChartDialog")


def _chart_grid_body() -> str:
    return _component_body("ChartGrid")


def _dashboard_body() -> str:
    return _component_body("Dashboard")


# ---------------------------------------------------------------------------
# AddZone: thin strip that expands on hover
# ---------------------------------------------------------------------------


def test_add_zone_component_declared():
    _assert_add_zone_declared()


def test_add_zone_height_10px_when_not_hovered():
    _assert_add_zone_hover_behavior()


def test_add_zone_height_36px_when_hovered():
    _assert_add_zone_hover_behavior()


def test_add_zone_height_driven_by_hovered_state():
    _assert_add_zone_hover_behavior()


def test_add_zone_shows_plus_icon_when_hovered():
    _assert_add_zone_hover_behavior()


def test_add_zone_has_mouse_enter_leave():
    _assert_add_zone_hover_behavior()


def test_add_zone_accepts_position_prop():
    _assert_signature_has_prop("AddZone", "position")


def test_add_zone_accepts_on_open_add_dialog_prop():
    _assert_add_zone_click_opens_dialog()


def test_add_zone_calls_on_open_add_dialog_on_click():
    _assert_add_zone_click_opens_dialog()


# ---------------------------------------------------------------------------
# AddZone placed before AND after the card grid
# ---------------------------------------------------------------------------


def test_add_zone_rendered_before_rows_loop():
    _assert_add_zone_positions_wrap_rows()


def test_add_zone_rendered_after_rows_loop_items():
    _assert_add_zone_positions_wrap_rows()


def test_add_zone_also_rendered_when_rows_empty():
    """When rows is empty, at least one AddZone must still render."""
    _assert_empty_rows_render_has_add_zone()


def test_empty_rows_branch_returns_add_zone():
    _assert_empty_rows_render_has_add_zone()
    body = _chart_grid_body()
    rows_return = body.index(
        'return /* @__PURE__ */ React.createElement("div"', body.index("if (!rows || rows.length === 0)")
    )
    assert "if (!rows || rows.length === 0)" in body[:rows_return]


# ---------------------------------------------------------------------------
# AddChartDialog: floating modal overlay
# ---------------------------------------------------------------------------


def test_add_chart_dialog_component_declared():
    _assert_add_chart_dialog_declared()


def test_add_chart_dialog_is_fixed_position_overlay():
    _assert_add_chart_dialog_fixed_overlay()


def test_add_chart_dialog_has_text_input():
    _assert_add_chart_dialog_has_input_controls()


def test_add_chart_dialog_posts_to_chart_action():
    _assert_add_chart_dialog_posts_action()


def test_add_chart_dialog_splices_at_position():
    """OnAdd is called with position so the chart is inserted at the correct index."""
    _assert_add_chart_dialog_closes_after_add()


def test_add_chart_dialog_handles_filter_actions():
    _assert_add_chart_dialog_handles_filter_actions()


def test_add_chart_dialog_accepts_position_prop():
    _assert_signature_has_prop("AddChartDialog", "position")


def test_add_chart_dialog_closes_after_successful_add():
    _assert_add_chart_dialog_closes_after_add()


def test_add_chart_dialog_dismissable_by_clicking_backdrop():
    _assert_add_chart_dialog_backdrop_dismissable()


# ---------------------------------------------------------------------------
# Does not require edit mode
# ---------------------------------------------------------------------------


def test_add_zone_in_chart_grid_not_gated_on_edit_mode():
    """AddZone must render regardless of editMode."""
    _assert_add_zone_not_edit_mode_gated()


def test_add_dialog_in_dashboard_not_gated_on_edit_mode():
    """AddChartDialog must render regardless of editMode."""
    _assert_add_dialog_not_edit_mode_gated()


# ---------------------------------------------------------------------------
# Dashboard wiring
# ---------------------------------------------------------------------------


def test_dashboard_has_add_dialog_position_state():
    _assert_dashboard_has_add_dialog_state()


def test_dashboard_handle_open_add_dialog_sets_position():
    _assert_dashboard_sets_add_dialog_position()


def test_dashboard_handle_add_from_dialog_inserts_into_rows():
    _assert_dashboard_splices_rows_on_add()


def test_dashboard_passes_on_open_add_dialog_to_chart_grid():
    _assert_chart_grid_call_opens_add_dialog()
