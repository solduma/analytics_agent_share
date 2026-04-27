"""Tests for the row reorder handoff and row-state updates in ChartJS.jsx."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _dashboard_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function Dashboard(")
    end = src.index("function normalizeChartsFromProps(", start)
    return src[start:end]


def _rows_reorder_body() -> str:
    body = _dashboard_body()
    start = body.index("function handleRowsReorder(")
    end = body.index("\n  }", start) + 4
    return body[start:end]


def test_handle_rows_reorder_declared_on_dashboard():
    body = _dashboard_body()
    assert "function handleRowsReorder(nextRows)" in body


def test_handle_rows_reorder_calls_set_rows_with_next_rows():
    body = _rows_reorder_body()
    assert "setRows(nextRows);" in body


def test_handle_rows_reorder_is_thin_handoff():
    body = _rows_reorder_body()
    assert "splice" not in body
    assert "fromRowIdx" not in body
    assert "toRowIdx" not in body
    assert "chartIds.indexOf" not in body


def test_dashboard_passes_handle_rows_reorder_to_chart_grid():
    body = _dashboard_body()
    assert "onReorder: handleRowsReorder" in body


def test_dashboard_reorder_flow_still_centers_row_state():
    body = _dashboard_body()
    assert "const [rows, setRows]" in body
    assert "rows," in body
    assert "onReorder: handleRowsReorder" in body
    assert "setRows(nextRows);" in body
    assert body.index("const [rows, setRows]") < body.index("function handleRowsReorder(nextRows)")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("onReorder: handleRowsReorder")


def test_dashboard_no_legacy_handle_reorder_function():
    body = _dashboard_body()
    assert "function handleReorder(" not in body


def test_dashboard_no_stubbed_reorder_ids():
    body = _dashboard_body()
    assert "void fromId" not in body
    assert "void toId" not in body


def test_dashboard_no_inline_reorder_scanning_logic_in_handoff():
    body = _rows_reorder_body()
    assert "fromRowIdx" not in body
    assert "toRowIdx" not in body
    assert "chartIds.indexOf" not in body
    assert "splice" not in body
    assert "return next.filter((row) => row.chartIds.length > 0)" not in body


def test_chart_grid_receives_rows_for_reorder_rendering():
    body = _dashboard_body()
    assert "ChartGrid" in body
    assert "charts," in body
    assert "rows," in body
    assert "filteredConfigs," in body


def test_chart_grid_keeps_reorder_callback_prop():
    body = _dashboard_body()
    assert "onReorder: handleRowsReorder" in body
    assert body.count("onReorder: handleRowsReorder") == 1


def test_reorder_handoff_stays_between_dashboard_and_chart_grid():
    body = _dashboard_body()
    assert body.index("function handleRowsReorder(nextRows)") < body.index("ChartGrid")
    assert body.index("rows,") < body.index("onReorder: handleRowsReorder")


def test_dashboard_row_updates_still_exist_for_non_reorder_paths():
    body = _dashboard_body()
    assert body.count("setRows(") >= 3
    assert "handleChartRemove" in body
    assert "handleAddFromDialog" in body
    assert "handleRowsReorder" in body


def test_rows_reorder_body_has_single_state_write():
    body = _rows_reorder_body()
    assert body.count("setRows(") == 1
    assert body.strip().startswith("function handleRowsReorder(nextRows)")
    assert body.strip().endswith("}")
    assert len(body.splitlines()) <= 4


def test_rows_reorder_body_does_not_touch_other_state():
    body = _rows_reorder_body()
    assert "setCharts(" not in body
    assert "setFilters(" not in body
    assert "setFilterValues(" not in body
    assert "setSelectedChartIds(" not in body
    assert "setAddDialogPosition(" not in body


def test_rows_reorder_body_mentions_next_rows_only():
    body = _rows_reorder_body()
    assert "nextRows" in body
    assert "prev" not in body
    assert "fromId" not in body
    assert "toId" not in body
    assert "row.chartIds" not in body


def test_dashboard_reorder_contract_uses_chart_grid_callback_name():
    body = _dashboard_body()
    assert "onReorder: handleRowsReorder" in body
    assert "handleRowsReorder(nextRows)" in body
    assert "function handleReorder(" not in body


def test_dashboard_reorder_sequence_keeps_grid_before_edit_panel():
    body = _dashboard_body()
    assert body.index("ChartGrid") < body.index("ElementWideChat")
    assert body.index("rows,") < body.index("ElementWideChat")
    assert body.index("onReorder: handleRowsReorder") < body.index("ElementWideChat")


def test_dashboard_keeps_filtered_configs_separate_from_reorder_handoff():
    body = _dashboard_body()
    assert "const filteredConfigs = useMemo(() => {" in body
    assert body.index("const filteredConfigs = useMemo(() => {") < body.index("function handleRowsReorder(nextRows)")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("filteredConfigs,")


def test_rows_reorder_body_has_no_return_value():
    body = _rows_reorder_body()
    assert "return" not in body


def test_dashboard_reorder_handoff_preserves_chart_grid_as_executor_boundary():
    body = _dashboard_body()
    assert "function handleRowsReorder(nextRows)" in body
    assert "onReorder: handleRowsReorder" in body
    assert "function handleReorder(" not in body
    assert "chartIds.indexOf" not in _rows_reorder_body()
    assert "splice" not in _rows_reorder_body()
    assert "setRows(nextRows);" in _rows_reorder_body()


def test_dashboard_reorder_boundary_avoids_index_math_in_dashboard_handoff():
    body = _rows_reorder_body()
    for marker in ("fromRowIdx", "fromColIdx", "toRowIdx", "toColIdx"):
        assert marker not in body


def test_dashboard_reorder_boundary_avoids_row_cloning_in_dashboard_handoff():
    body = _rows_reorder_body()
    assert "prev.map((row) => ({ ...row, chartIds: [...row.chartIds] }))" not in body
    assert "chartIds: [...row.chartIds]" not in body


def test_dashboard_reorder_boundary_keeps_callback_near_other_handlers():
    body = _dashboard_body()
    assert body.index("function handleChartRemove(id)") < body.index("function handleRowsReorder(nextRows)")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("function handleOpenAddDialog(position)")


def test_chart_grid_receives_reorder_callback_alongside_add_callback():
    body = _dashboard_body()
    assert body.index("onReorder: handleRowsReorder") < body.index("onOpenAddDialog: handleOpenAddDialog")


def test_rows_reorder_handoff_does_not_reference_drag_state():
    body = _rows_reorder_body()
    assert "draggedId" not in body
    assert "dropTargetId" not in body
    assert "capturePositions" not in body


def test_dashboard_reorder_boundary_leaves_drag_runtime_to_chart_grid():
    body = _dashboard_body()
    assert "draggedId" not in body
    assert "dropTargetId" not in body
    assert "capturePositions" not in body
    assert "onReorder: handleRowsReorder" in body
    assert "useFlipAnimation," in body
    assert "getChartOrderKey" in body


def test_dashboard_reorder_handoff_stays_single_parameter():
    body = _rows_reorder_body()
    assert body.splitlines()[0].strip() == "function handleRowsReorder(nextRows) {"


def test_dashboard_reorder_contract_exposes_next_rows_name_to_chart_grid():
    body = _dashboard_body()
    assert "function handleRowsReorder(nextRows)" in body
    assert "onReorder: handleRowsReorder" in body
    assert "nextRows" in _rows_reorder_body()


def test_rows_reorder_handoff_does_not_mix_with_filter_logic():
    body = _rows_reorder_body()
    assert "filterValues" not in body
    assert "effectiveFilters" not in body
    assert "applyFilters" not in body


def test_rows_reorder_handoff_does_not_mix_with_selection_logic():
    body = _rows_reorder_body()
    assert "selectedChartIds" not in body
    assert "handleCardClick" not in body


def test_dashboard_reorder_boundary_preserves_chart_grid_composition():
    body = _dashboard_body()
    assert "ChartCard," in body
    assert "AddZone," in body
    assert "ColAddZone," in body
    assert "DragHandle," in body
    assert "ChartCanvas," in body
    assert "onReorder: handleRowsReorder" in body


def test_dashboard_reorder_boundary_uses_rows_state_not_chart_order_array():
    body = _dashboard_body()
    assert "const [rows, setRows]" in body
    assert "chartOrder" not in body
    assert "setChartOrder" not in body


def test_dashboard_reorder_handoff_keeps_chart_grid_before_add_dialog():
    body = _dashboard_body()
    assert body.index("ChartGrid") < body.index("AddChartDialog")
    assert body.index("onReorder: handleRowsReorder") < body.index("AddChartDialog")


def test_rows_reorder_handoff_uses_direct_assignment_only():
    body = _rows_reorder_body()
    assert "=" not in body.replace("setRows(nextRows);", "")


def test_rows_reorder_handoff_is_smaller_than_dashboard_body():
    body = _rows_reorder_body()
    dashboard = _dashboard_body()
    assert len(body) < len(dashboard)
    assert len(body.splitlines()) < len(dashboard.splitlines())


def test_dashboard_reorder_contract_still_passes_rows_before_filtered_configs():
    body = _dashboard_body()
    assert body.index("rows,") < body.index("filteredConfigs,")
    assert body.index("filteredConfigs,") < body.index("onReorder: handleRowsReorder")


def test_rows_reorder_handoff_contains_no_arrays_or_objects_literals():
    body = _rows_reorder_body()
    assert "[" not in body
    assert "{" not in body.replace("function handleRowsReorder(nextRows) {", "", 1).replace("}", "", 1)


def test_dashboard_reorder_contract_stays_explicit():
    body = _dashboard_body()
    assert "rows," in body
    assert "onReorder: handleRowsReorder" in body
    assert "handleRowsReorder(nextRows)" in body
    assert "setRows(nextRows);" in body


def test_dashboard_reorder_handoff_keeps_no_inline_algorithm_comments():
    body = _rows_reorder_body()
    assert "insert" not in body.lower()
    assert "splice" not in body
    assert "setRows(nextRows);" in body


def test_dashboard_reorder_handoff_avoids_mutation_words():
    body = _rows_reorder_body().lower()
    assert "splice" not in body
    assert "filter(" not in body
    assert "map(" not in body
    assert "clone" not in body


def test_dashboard_reorder_contract_uses_rows_callback_once():
    body = _dashboard_body()
    assert body.count("handleRowsReorder") == 2
    assert body.count("onReorder: handleRowsReorder") == 1
    assert body.count("function handleRowsReorder(nextRows)") == 1


def test_rows_reorder_handoff_has_no_conditionals():
    body = _rows_reorder_body()
    assert "if (" not in body
    assert "?" not in body


def test_dashboard_reorder_boundary_leaves_flip_hook_to_chart_grid_props():
    body = _dashboard_body()
    assert "useFlipAnimation," in body
    assert "getChartOrderKey" in body
    assert body.index("onReorder: handleRowsReorder") < body.index("useFlipAnimation,")
    assert body.index("useFlipAnimation,") < body.index("getChartOrderKey")


def test_rows_reorder_handoff_does_not_call_helpers():
    body = _rows_reorder_body()
    assert "handle" not in body.replace("function handleRowsReorder(nextRows)", "")
    assert "get" not in body
    assert "use" not in body


def test_dashboard_reorder_contract_is_row_based():
    body = _dashboard_body()
    assert "const [rows, setRows]" in body
    assert "rows," in body
    assert "function handleRowsReorder(nextRows)" in body
    assert "setRows(nextRows);" in body
    assert "onReorder: handleRowsReorder" in body
    assert "chartOrder" not in body
    assert "setChartOrder" not in body


def test_dashboard_reorder_handoff_not_coupled_to_chart_lookup_map():
    body = _rows_reorder_body()
    assert "chartMap" not in body
    assert "filteredConfigs" not in body
    assert "charts" not in body


def test_dashboard_reorder_contract_keeps_chart_grid_between_filters_and_edit_panel():
    body = _dashboard_body()
    assert body.index("FilterBar") < body.index("ChartGrid")
    assert body.index("ChartGrid") < body.index("ElementWideChat")


def test_rows_reorder_handoff_is_plain_setter_wrapper():
    body = _rows_reorder_body()
    assert body.strip() == "function handleRowsReorder(nextRows) {\n    setRows(nextRows);\n  }"


def test_dashboard_reorder_boundary_keeps_callback_named_for_rows():
    body = _dashboard_body()
    assert "handleRowsReorder" in body
    assert "handleReorder" not in body


def test_dashboard_rows_reorder_contract_remains_explicitly_wired():
    body = _dashboard_body()
    assert _rows_reorder_body() in body
    assert "onReorder: handleRowsReorder" in body
    assert "rows," in body


def test_rows_reorder_handoff_has_no_semicolon_free_style():
    body = _rows_reorder_body()
    assert "setRows(nextRows);" in body
    assert "setRows(nextRows)" in body
    assert body.count(";") >= 1


def test_dashboard_reorder_contract_uses_row_state_and_callback_only():
    body = _dashboard_body()
    snippet = body[body.index("function handleRowsReorder(nextRows)") : body.index("ElementWideChat")]
    assert "function handleRowsReorder(nextRows)" in snippet
    assert "setRows(nextRows);" in snippet
    assert "ChartGrid" in snippet
    assert "rows," in snippet
    assert "onReorder: handleRowsReorder" in snippet
    assert "chartIds.indexOf" not in snippet
    assert "splice" not in snippet
    assert "fromRowIdx" not in snippet
    assert "toRowIdx" not in snippet
    assert "function handleReorder(" not in snippet
    assert "return next.filter((row) => row.chartIds.length > 0)" not in snippet


def test_dashboard_reorder_boundary_keeps_add_dialog_after_grid():
    body = _dashboard_body()
    assert body.index("ChartGrid") < body.index("AddChartDialog")


def test_rows_reorder_handoff_contains_exactly_one_identifier_target():
    body = _rows_reorder_body()
    assert body.count("nextRows") == 2
    assert body.count("setRows") == 1
    assert body.count("handleRowsReorder") == 1


def test_dashboard_reorder_contract_still_routes_through_chart_grid_prop():
    body = _dashboard_body()
    assert "onReorder: handleRowsReorder" in body
    assert "ChartGrid" in body
    assert body.index("ChartGrid") < body.index("onReorder: handleRowsReorder")


def test_rows_reorder_handoff_has_no_nested_blocks():
    body = _rows_reorder_body()
    assert body.count("{") == 1
    assert body.count("}") == 1


def test_dashboard_reorder_boundary_does_not_inline_flip_capture():
    body = _rows_reorder_body()
    assert "capturePositions" not in body


def test_dashboard_reorder_contract_avoids_chart_level_reassignment_logic():
    body = _dashboard_body()
    snippet = body[body.index("function handleRowsReorder(nextRows)") : body.index("ChartGrid")]
    assert "chartIds.filter" not in snippet
    assert "chartIds.map" not in snippet


def test_rows_reorder_handoff_remains_callback_style():
    body = _rows_reorder_body()
    assert body.startswith("function handleRowsReorder(nextRows)")
    assert body.endswith("}\n") or body.endswith("}")


def test_dashboard_reorder_contract_keeps_chart_grid_props_grouped():
    body = _dashboard_body()
    snippet = body[body.index("ChartGrid") : body.index("ElementWideChat")]
    assert "charts," in snippet
    assert "rows," in snippet
    assert "filteredConfigs," in snippet
    assert "onReorder: handleRowsReorder" in snippet


def test_rows_reorder_handoff_is_free_of_boolean_logic():
    body = _rows_reorder_body()
    assert "&&" not in body
    assert "||" not in body


def test_dashboard_reorder_boundary_preserves_handler_sequence():
    body = _dashboard_body()
    _ = body.index("function handleChartRemove(id)")
    rows_idx = body.index("function handleRowsReorder(nextRows)")
    add_idx = body.index("function handleOpenAddDialog(position)")
    assert rows_idx < add_idx
    assert rows_idx > body.index("function handleChartRemove(id)")


def test_rows_reorder_handoff_has_no_object_spread():
    body = _rows_reorder_body()
    assert "..." not in body


def test_dashboard_reorder_contract_still_uses_rows_prop_name():
    body = _dashboard_body()
    assert "rows," in body
    assert "rowState={rows}" not in body
    assert "onRowsReorder={handleRowsReorder}" not in body


def test_rows_reorder_handoff_no_temp_variables():
    body = _rows_reorder_body()
    assert "const " not in body
    assert "let " not in body


def test_dashboard_reorder_contract_keeps_callback_inside_dashboard():
    body = _dashboard_body()
    assert "function handleRowsReorder(nextRows)" in body
    assert body.index("function handleRowsReorder(nextRows)") > body.index("function handleChartRemove(id)")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("ChartGrid")


def test_rows_reorder_handoff_only_uses_rows_setter_and_param():
    body = _rows_reorder_body()
    assert "setRows(nextRows);" in body
    assert body.count("nextRows") == 2
    assert body.count("setRows") == 1
