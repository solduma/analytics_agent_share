"""Structural tests for ChartJS.jsx — verify key component declarations and layout properties."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"
APP_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/app.py"
FRONTEND_PACKAGE_JSON_PATH = Path(__file__).parents[2] / "packages/ui/frontend/package.json"
VENDOR_VITE_CONFIG_PATH = Path(__file__).parents[2] / "packages/ui/frontend/vite.config.js"
CUSTOM_ELEMENTS_VITE_CONFIG_PATH = Path(__file__).parents[2] / "packages/ui/frontend/vite.custom-elements.config.js"
FRONTEND_CHARTJS_ENTRY_PATH = Path(__file__).parents[2] / "packages/ui/frontend/src/chartjs/entry/ChartJS.jsx"
FRONTEND_VENDOR_ENTRY_PATH = Path(__file__).parents[2] / "packages/ui/frontend/src/index.js"


def _source() -> str:
    return JSX_PATH.read_text()


def _component_body(name: str, next_name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    end = src.index(f"function {next_name}(", start)
    return src[start:end]


def _component_signature(name: str) -> str:
    src = _source()
    start = src.index(f"function {name}(")
    sig_end = src.index(") {", start) + 1
    return src[start:sig_end]


def _assert_in_order(text: str, *parts: str) -> None:
    pos = -1
    for part in parts:
        next_pos = text.index(part, pos + 1)
        assert next_pos > pos
        pos = next_pos


def _chart_grid_body() -> str:
    return _component_body("ChartGrid", "EditModeToggle")


def _dashboard_body() -> str:
    return _component_body("Dashboard", "ChartJS")


def _dashboard_usage_snippet(tag: str, width: int = 320) -> str:
    body = _dashboard_body()
    pos = body.index(tag)
    return body[pos : pos + width]


def _element_wide_chat_body() -> str:
    return _component_body("ElementWideChat", "labelToDateValue")


def _filter_bar_body() -> str:
    return _component_body("FilterBar", "labelToDateValue")


def _add_dialog_body() -> str:
    return _component_body("AddChartDialog", "AddZone")


def _add_dialog_sig() -> str:
    return _component_signature("AddChartDialog")


def _chart_card_body() -> str:
    return _component_body("ChartCard", "getChartOrderKey")


def _chart_card_sig() -> str:
    return _component_signature("ChartCard")


def _chart_canvas_body() -> str:
    return _component_body("ChartCanvas", "DragHandle")


def _chart_grid_sig() -> str:
    return _component_signature("ChartGrid")


def test_custom_element_declared():
    body = _source()
    assert "function ChartJS()" in body
    assert "ChartJS as default" in body


def test_chartjs_uses_global_props_instead_of_component_arg():
    sig = _component_signature("ChartJS")
    assert sig.strip() == "function ChartJS()"

    source = _source()
    wrapper = source[source.index("function ChartJS(") : source.index("export {", source.index("function ChartJS("))]

    assert "const charts = normalizeChartsFromProps();" in wrapper
    assert "const filters = normalizeFiltersFromProps();" in wrapper
    assert "const dashboardId = normalizeDashboardIdFromProps();" in wrapper
    assert "const apiBase = normalizeApiBaseFromProps();" in wrapper
    assert (
        "return /* @__PURE__ */ React.createElement(Dashboard, { charts, filters, dashboardId, apiBase });" in wrapper
    )

    assert "props." not in wrapper
    assert "useState(" not in wrapper
    assert "handleFilterChange" not in wrapper
    assert "ChartGrid" not in wrapper
    assert "FilterBar" not in wrapper
    assert "EditModeToggle" not in wrapper

    assert "function normalizeChartsFromProps()" in source
    assert (
        'return props.charts || (props.config ? [{ id: "chart-0", title: props.title || "", config: props.config, filteredBy: [] }] : []);'
        in source
    )
    assert "return props.filters || [];" in source
    assert 'return props.dashboardId || "dashboard-0";' in source
    assert 'return props.apiBase || "";' in source
    assert source.index("function normalizeChartsFromProps()") < source.index("function ChartJS()")
    assert source.index("function ChartJS()") < source.index("export {")
    assert source.rindex("normalizeChartsFromProps,") > source.index("export {")
    assert source.rindex("normalizeFiltersFromProps,") > source.index("export {")
    assert source.rindex("normalizeDashboardIdFromProps,") > source.index("export {")
    assert source.rindex("normalizeApiBaseFromProps,") > source.index("export {")
    assert source.rindex("ChartJS as default") > source.index("export {")
    assert source.count("props.config") >= 1
    assert source.count("props.title") >= 1
    assert source.count("chart-0") >= 1
    assert source.count("filteredBy: []") >= 1
    assert wrapper.strip().startswith("function ChartJS()")
    assert wrapper.strip().endswith("}")
    assert len(wrapper.splitlines()) < 10
    assert wrapper.count("React.createElement(Dashboard") == 1
    assert (
        wrapper.index("const charts = normalizeChartsFromProps();")
        < wrapper.index("const filters = normalizeFiltersFromProps();")
        < wrapper.index("const dashboardId = normalizeDashboardIdFromProps();")
        < wrapper.index("const apiBase = normalizeApiBaseFromProps();")
        < wrapper.index(
            "return /* @__PURE__ */ React.createElement(Dashboard, { charts, filters, dashboardId, apiBase });"
        )
    )
    assert "props.config" not in wrapper
    assert "props.title" not in wrapper
    assert "chart-0" not in wrapper
    assert "filteredBy: []" not in wrapper
    assert "function Dashboard(" not in wrapper
    assert "export {" not in wrapper
    assert "ChartJS as default" not in wrapper
    assert "normalizeChartsFromProps," not in wrapper
    assert "normalizeFiltersFromProps," not in wrapper
    assert "normalizeDashboardIdFromProps," not in wrapper
    assert "normalizeApiBaseFromProps," not in wrapper
    assert wrapper.count("props.") == 0
    assert wrapper.count("function normalize") == 0
    assert wrapper.count("function Dashboard(") == 0


def test_custom_element_has_no_local_render_bootstrap():
    body = _source()
    assert "render(/* @__PURE__ */ React.createElement(ChartJS" not in body
    assert "render(<ChartJS" not in body


def test_frontend_entry_exports_component_without_render_bootstrap():
    body = FRONTEND_CHARTJS_ENTRY_PATH.read_text()
    assert "function ChartJS()" in body
    assert "ChartJS as default" in body or "export default ChartJS;" in body
    assert "render(<ChartJS" not in body
    assert "createRoot(" not in body


def test_chartjs_remains_single_public_custom_element_entrypoint():
    bundled = _source()
    authored = FRONTEND_CHARTJS_ENTRY_PATH.read_text()

    assert bundled.count("function ChartJS()") == 1
    assert authored.count("function ChartJS()") == 1
    assert bundled.count("ChartJS as default") == 1
    assert authored.count("ChartJS as default") == 1
    assert bundled.count("export default ChartJS;") == 0
    assert authored.count("export default ChartJS;") == 0
    assert bundled.count("render(/* @__PURE__ */ React.createElement(ChartJS") == 0
    assert authored.count("render(<ChartJS") == 0
    assert authored.count("createRoot(") == 0
    assert bundled.index("function ChartJS()") < bundled.index("export {")
    assert authored.index("function ChartJS()") < authored.index("export {")


def test_frontend_entry_uses_global_props_contract():
    body = FRONTEND_CHARTJS_ENTRY_PATH.read_text()
    assert "// Chainlit injects `props` globally for custom elements." in body
    assert "function ChartJS()" in body
    assert "const charts = normalizeChartsFromProps();" in body
    assert "const filters = normalizeFiltersFromProps();" in body
    assert "const dashboardId = normalizeDashboardIdFromProps();" in body
    assert "const apiBase = normalizeApiBaseFromProps();" in body
    assert "function normalizeChartsFromProps()" in body
    assert "function normalizeFiltersFromProps()" in body
    assert "function normalizeDashboardIdFromProps()" in body
    assert "function normalizeApiBaseFromProps()" in body
    assert (
        'return props.charts || (props.config ? [{ id: "chart-0", title: props.title || "", config: props.config, filteredBy: [] }] : []);'
        in body
    )
    assert "return props.filters || [];" in body
    assert 'return props.dashboardId || "dashboard-0";' in body
    assert 'return props.apiBase || "";' in body
    assert "return <Dashboard charts={charts} filters={filters} dashboardId={dashboardId} apiBase={apiBase} />;" in body

    wrapper = body[body.index("function ChartJS()") : body.index("export {", body.index("function ChartJS()"))]
    assert "props." not in wrapper
    assert "useState(" not in wrapper
    assert "handleFilterChange" not in wrapper
    assert "ChartGrid" not in wrapper
    assert "FilterBar" not in wrapper
    assert "EditModeToggle" not in wrapper


def test_frontend_entry_handles_new_row_add_positions_without_after_offset():
    body = FRONTEND_CHARTJS_ENTRY_PATH.read_text()
    assert "function handleAddFromDialog(chart, position)" in body
    assert 'if (position.type === "new-row")' in body
    assert "const insertAt = Math.max(0, Math.min(position.rowIndex, prev.length));" in body
    assert "position.afterOffset" not in body


def test_frontend_entry_inserts_in_row_positions_horizontally():
    body = FRONTEND_CHARTJS_ENTRY_PATH.read_text()
    assert 'if (position.type === "in-row")' in body
    assert "if (row.id !== position.rowId) return row;" in body
    assert "const insertAt = Math.max(0, Math.min(position.colIndex, row.chartIds.length));" in body
    assert "chartIds: [...row.chartIds.slice(0, insertAt), chart.id, ...row.chartIds.slice(insertAt)]," in body


def test_filter_bar_accepts_extracted_date_filter_helpers():
    body = _filter_bar_body()
    assert "getDateFilterBounds" in body
    assert "getDateFilterDisplayValue" in body
    assert "dateValueToIndex" in body


def test_app_keeps_chartjs_custom_element_contract():
    body = APP_PATH.read_text()
    assert 'name="ChartJS"' in body
    assert "props={" in body
    assert '"dashboardId": dashboard_id' in body or "dashboardId" in body


def test_frontend_package_has_custom_element_build_script():
    body = FRONTEND_PACKAGE_JSON_PATH.read_text()
    assert '"build:custom-elements"' in body


def test_custom_elements_vite_config_exists():
    body = CUSTOM_ELEMENTS_VITE_CONFIG_PATH.read_text()
    assert "entry:" in body
    assert "ChartJS.jsx" in body
    assert "public/elements" in body


def test_custom_elements_vite_config_emits_generated_chartjs_artifact():
    body = CUSTOM_ELEMENTS_VITE_CONFIG_PATH.read_text()
    assert 'fileName: () => "ChartJS.jsx"' in body
    assert 'outDir: "../src/analytics_agent_ui/public/elements"' in body
    assert "banner:" in body
    assert "Generated file. Do not edit directly." in body
    assert "Source: packages/ui/frontend/src/chartjs/entry/ChartJS.jsx" in body


def test_generated_chartjs_artifact_exists_with_expected_banner():
    body = _source()
    assert body.startswith("import React") or body.startswith("// Generated file. Do not edit directly.")
    assert "function ChartJS()" in body


def test_generated_chartjs_artifact_keeps_chartjs_bundle_loader_contract():
    body = _source()
    assert 'const BUNDLE_SRC = "/public/chartjs.bundle.js";' in body
    assert 'script[src="${BUNDLE_SRC}"]' in body
    assert "script.src = BUNDLE_SRC;" in body


def test_vendor_vite_config_still_targets_chartjs_bundle():
    body = VENDOR_VITE_CONFIG_PATH.read_text()
    assert "chartjs.bundle.js" in body


def test_chart_grid_component_declared():
    assert "function ChartGrid(" in _source()


def test_chart_grid_accepts_charts_prop():
    assert "charts" in _chart_grid_sig()


def test_chart_grid_accepts_rows_prop():
    assert "rows" in _chart_grid_sig()


def test_chart_grid_accepts_filtered_configs_prop():
    assert "filteredConfigs" in _chart_grid_sig()


def test_chart_grid_accepts_edit_mode_prop():
    assert "editMode" in _chart_grid_sig()


def test_chart_grid_accepts_selected_chart_ids_prop():
    assert "selectedChartIds" in _chart_grid_sig()


def test_chart_grid_accepts_on_card_click_prop():
    assert "onCardClick" in _chart_grid_sig()


def test_chart_grid_accepts_on_reorder_prop():
    assert "onReorder" in _chart_grid_sig()


def test_chart_grid_accepts_on_open_add_dialog_prop():
    assert "onOpenAddDialog" in _chart_grid_sig()


def test_chart_grid_renders_rows_mapping():
    body = _chart_grid_body()
    assert "rows.map((row, rowIdx) =>" in body


def test_chart_grid_builds_chart_map():
    body = _chart_grid_body()
    assert "const chartMap = useMemo(() => {" in body
    assert "for (const c of charts) m[c.id] = c;" in body


def test_chart_grid_uses_flip_animation_order_key():
    body = _chart_grid_body()
    assert "getChartOrderKey(rows)" in body
    assert "useFlipAnimation(cardRefs, chartOrderKey)" in body


def test_flip_helpers_declared_before_chart_grid():
    body = _source()
    assert "function getChartOrderKey(rows)" in body
    assert "function captureFlipPositions(cardRefs)" in body
    assert "function applyFlipAnimation(cardRefs, prevRects)" in body
    assert body.index("function getChartOrderKey(rows)") < body.index("function useFlipAnimation(")
    assert "function ChartGrid(" in body or "ChartGrid({" in body


def test_use_flip_animation_uses_extracted_capture_helper():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "prevRects.current = captureFlipPositions(cardRefs);" in segment


def test_use_flip_animation_uses_extracted_apply_helper():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "applyFlipAnimation(cardRefs, prev);" in segment


def test_apply_flip_animation_preserves_transform_sequence():
    body = _source()
    start = body.index("function applyFlipAnimation(")
    end = body.index("function useFlipAnimation(", start)
    segment = body[start:end]
    assert 'el.style.transition = "none";' in segment
    assert "el.style.transform = `translate(${dx}px,${dy}px)`;" in segment
    assert 'el.style.transition = "transform 300ms cubic-bezier(0.25,0.46,0.45,0.94)";' in segment
    assert 'el.style.transform = "";' in segment


def test_capture_flip_positions_reads_rects_from_card_refs():
    body = _source()
    start = body.index("function captureFlipPositions(")
    end = body.index("function applyFlipAnimation(", start)
    segment = body[start:end]
    assert "for (const [id, el] of Object.entries(cardRefs.current))" in segment
    assert "snap[id] = el.getBoundingClientRect();" in segment
    assert "return snap;" in segment


def test_get_chart_order_key_uses_row_ids_and_chart_ids():
    body = _source()
    start = body.index("function getChartOrderKey(rows)")
    end = body.index("function captureFlipPositions(", start)
    segment = body[start:end]
    assert "row.id" in segment
    assert 'row.chartIds.join(",")' in segment
    assert '.join("|")' in segment


def test_chart_grid_drop_still_captures_positions_before_reorder():
    body = _chart_grid_body()
    drop_pos = body.index("function handleDrop(targetId)")
    end = body.index("\n  }", drop_pos) + 4
    segment = body[drop_pos:end]
    assert "capturePositions();" in segment
    assert segment.index("capturePositions();") < segment.index("onReorder(")


def test_use_flip_animation_returns_capture_positions():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "return { capturePositions };" in segment


def test_use_flip_animation_keeps_chart_order_key_dependency():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "}, [cardRefs, chartOrderKey]);" in segment


def test_apply_flip_animation_skips_tiny_movements():
    body = _source()
    start = body.index("function applyFlipAnimation(")
    end = body.index("function useFlipAnimation(", start)
    segment = body[start:end]
    assert "if (Math.abs(dy) < 1 && Math.abs(dx) < 1) continue;" in segment


def test_apply_flip_animation_ignores_missing_previous_rects():
    body = _source()
    start = body.index("function applyFlipAnimation(")
    end = body.index("function useFlipAnimation(", start)
    segment = body[start:end]
    assert "if (!el || !prevRects[id]) continue;" in segment


def test_apply_flip_animation_noops_without_prev_rects():
    body = _source()
    start = body.index("function applyFlipAnimation(")
    end = body.index("function useFlipAnimation(", start)
    segment = body[start:end]
    assert "if (!prevRects) return;" in segment


def test_use_flip_animation_clears_previous_rects_after_use():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "prevRects.current = null;" in segment
    assert segment.index("prevRects.current = null;") < segment.index("applyFlipAnimation(cardRefs, prev);")


def test_use_flip_animation_stores_prev_rects_in_ref():
    body = _source()
    start = body.index("function useFlipAnimation(")
    end = body.index("function AddZone(", start)
    segment = body[start:end]
    assert "const prevRects = useRef(null);" in segment


def test_chart_grid_passes_filtered_config_to_chart_card():
    body = _chart_grid_body()
    assert "filteredConfig: filteredConfigs[chartId]" in body


def test_edit_mode_toggle_declared():
    assert "function EditModeToggle(" in _source()


def test_edit_mode_toggle_accepts_edit_mode_prop():
    sig = _component_signature("EditModeToggle")
    assert "editMode" in sig


def test_edit_mode_toggle_accepts_on_toggle_prop():
    sig = _component_signature("EditModeToggle")
    assert "onToggle" in sig


def test_dashboard_component_declared():
    assert "function Dashboard(" in _source()


def test_dashboard_remains_main_orchestration_layer():
    body = _dashboard_body()
    required_markers = (
        "const [charts, setCharts] = useState(initialCharts);",
        "const [rows, setRows] = useState(() => initialCharts.map((c) => ({ id: `row-${c.id}`, chartIds: [c.id] })));",
        "const [filters, setFilters] = useState(initialFilters);",
        "const [filterValues, setFilterValues] = useState(() => getInitialFilterValues(initialFilters, initialCharts));",
        "const [editMode, setEditMode] = useState(false);",
        "const [selectedChartIds, setSelectedChartIds] = useState(/* @__PURE__ */ new Set());",
        "const [widgetHovered, setWidgetHovered] = useState(false);",
        "const [addDialogPosition, setAddDialogPosition] = useState(null);",
        "const effectiveFilters = useMemo(",
        "const filteredConfigs = useMemo(() => {",
        "function handleToggleEditMode()",
        "function handleCardClick(id)",
        "function handleFilterChange(filterId, value)",
        "function handleChartRemove(id)",
        "function handleRowsReorder(nextRows)",
        "function handleOpenAddDialog(position)",
        "function handleAddFromDialog(chart, position)",
        "function handleRemoveFilter(filterId)",
        "EditModeToggle",
        "FilterBar",
        "ChartGrid",
        "ElementWideChat",
        "AddChartDialog",
        "onRemoveCard: handleChartRemove",
        "onOpenAddDialog: handleOpenAddDialog",
        "onReorder: handleRowsReorder",
        "onCardClick: handleCardClick",
        "onFilterChange: handleFilterChange",
        "onRemoveFilter: handleRemoveFilter",
        "onAdd: handleAddFromDialog",
        "onClose: () => setAddDialogPosition(null)",
        "onToggle: handleToggleEditMode",
        "effectiveFilters.length > 0",
        "editMode &&",
        "addDialogPosition !== null &&",
    )
    for marker in required_markers:
        assert marker in body

    assert body.index("const effectiveFilters = useMemo(") < body.index("FilterBar")
    assert body.index("const filteredConfigs = useMemo(() => {") < body.index("ChartGrid")
    assert body.index("function handleFilterChange(filterId, value)") < body.index("FilterBar")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("ChartGrid")
    assert body.index("function handleOpenAddDialog(position)") < body.index("AddChartDialog")
    assert body.index("function handleAddFromDialog(chart, position)") < body.index("AddChartDialog")
    assert body.index("function handleRemoveFilter(filterId)") < body.index("FilterBar")
    assert body.index("EditModeToggle") < body.index("FilterBar") < body.index("ChartGrid")
    assert body.index("ChartGrid") < body.index("ElementWideChat") < body.index("AddChartDialog")
    assert body.count("function handle") >= 7
    assert body.count("useState(") >= 6
    assert body.count("useMemo(") >= 2
    assert body.count("handleToggleEditMode") >= 2
    assert body.count("handleCardClick") >= 2
    assert body.count("handleFilterChange") >= 2
    assert body.count("handleChartRemove") >= 2
    assert body.count("handleRowsReorder") >= 2
    assert body.count("handleOpenAddDialog") >= 2
    assert body.count("handleAddFromDialog") >= 2
    assert body.count("handleRemoveFilter") >= 2
    assert body.count("effectiveFilters") >= 4
    assert body.count("filteredConfigs") >= 2
    assert body.count("setFilterValues") >= 3
    assert body.count("position: addDialogPosition") == 1
    assert body.count("delete next[filterId]") == 1
    assert body.count("effectiveFilters.length > 0") == 1
    assert body.count("addDialogPosition !== null &&") == 1
    assert body.strip().startswith("function Dashboard(")
    assert body.strip().endswith("}")
    assert len(body.splitlines()) > 120
    assert len(body) > 3000
    assert "function ChartJS()" not in body.split("function ChartJS()", 1)[0]
    assert "function ChartJS()" not in body


def test_dashboard_orchestration_focuses_on_state_and_wiring():
    body = _dashboard_body()
    assert "function ChartJS()" not in body.split("function ChartJS()", 1)[0]
    assert "function ChartJS()" not in body
    assert "return /* @__PURE__ */ React.createElement(Dashboard" not in body
    assert body.index("function Dashboard(") < body.index("return /* @__PURE__ */ React.createElement(")
    assert body.index("function handleToggleEditMode()") < body.index("return /* @__PURE__ */ React.createElement(")
    assert body.index("function handleRemoveFilter(filterId)") < body.index(
        "return /* @__PURE__ */ React.createElement("
    )
    assert body.index("return /* @__PURE__ */ React.createElement(") < body.index("EditModeToggle")
    assert body.count("React.createElement(") >= 5


def test_dashboard_orchestration_layer_regression_guard():
    body = _dashboard_body()
    assert "const effectiveFilters = useMemo(" in body
    assert "const filteredConfigs = useMemo(() => {" in body
    assert "function handleToggleEditMode()" in body
    assert "function handleCardClick(id)" in body
    assert "function handleFilterChange(filterId, value)" in body
    assert "function handleChartRemove(id)" in body
    assert "function handleRowsReorder(nextRows)" in body
    assert "function handleOpenAddDialog(position)" in body
    assert "function handleAddFromDialog(chart, position)" in body
    assert "function handleRemoveFilter(filterId)" in body
    assert "FilterBar" in body
    assert "ChartGrid" in body
    assert "ElementWideChat" in body
    assert "AddChartDialog" in body
    assert body.index("const effectiveFilters = useMemo(") < body.index("FilterBar")
    assert body.index("const filteredConfigs = useMemo(() => {") < body.index("ChartGrid")
    assert body.index("function handleFilterChange(filterId, value)") < body.index("FilterBar")
    assert body.index("function handleRowsReorder(nextRows)") < body.index("ChartGrid")
    assert body.index("function handleOpenAddDialog(position)") < body.index("AddChartDialog")
    assert body.index("EditModeToggle") < body.index("FilterBar") < body.index("ChartGrid")
    assert body.index("ChartGrid") < body.index("ElementWideChat") < body.index("AddChartDialog")
    assert "function ChartJS()" not in body.split("function ChartJS()", 1)[0]
    assert "function ChartJS()" not in body
    assert len(body) > 3000
    assert len(body.splitlines()) > 120


def test_dashboard_main_orchestration_layer_regression_guard():
    test_dashboard_orchestration_layer_regression_guard()


def test_keep_dashboard_as_the_main_orchestration_layer_until_later_cleanup():
    test_dashboard_orchestration_layer_regression_guard()


def test_dashboard_child_order_stays_editmode_filterbar_chartgrid_chat_dialog():
    body = _dashboard_body()
    assert body.index("EditModeToggle") < body.index("FilterBar") < body.index("ChartGrid")
    assert body.index("ChartGrid") < body.index("ElementWideChat") < body.index("AddChartDialog")


def test_dashboard_keeps_local_state_for_layout_and_selection():
    body = _dashboard_body()
    assert "const [rows, setRows]" in body
    assert "const [selectedChartIds, setSelectedChartIds]" in body
    assert "const [addDialogPosition, setAddDialogPosition]" in body
    assert "function handleCardClick(id)" in body
    assert "function handleRowsReorder(nextRows)" in body
    assert "function handleOpenAddDialog(position)" in body
    assert "function handleAddFromDialog(chart, position)" in body
    assert "setSelectedChartIds(" in body
    assert "setRows(" in body
    assert "setAddDialogPosition(" in body


def test_dashboard_keeps_local_state_for_filters():
    body = _dashboard_body()
    assert "const [filters, setFilters]" in body
    assert "const [filterValues, setFilterValues]" in body
    assert "const effectiveFilters = useMemo(" in body
    assert "const filteredConfigs = useMemo(() => {" in body
    assert "function handleFilterChange(filterId, value)" in body
    assert "function handleRemoveFilter(filterId)" in body
    assert "setFilters(" in body
    assert "setFilterValues(" in body
    assert "FilterBar" in body


def test_dashboard_keeps_local_state_for_edit_mode_and_chat_wiring():
    body = _dashboard_body()
    assert "const [editMode, setEditMode]" in body
    assert "const [widgetHovered, setWidgetHovered]" in body
    assert "function handleToggleEditMode()" in body
    assert "EditModeToggle" in body
    assert "ElementWideChat" in body
    assert "setEditMode(" in body
    assert "setWidgetHovered(" in body
    assert "selectedChartIds" in body
    assert "setCharts" in body
    assert "setRows" in body
    assert "setFilters" in body
    assert "setFilterValues" in body


def test_dashboard_still_composes_extracted_children_from_one_place():
    body = _dashboard_body()
    for child in ("FilterBar", "ChartGrid", "ElementWideChat", "AddChartDialog", "EditModeToggle"):
        assert child in body


def test_dashboard_responsibilities_not_moved_out_yet():
    body = _dashboard_body()
    assert "function Dashboard(" in body
    assert "const [charts, setCharts]" in body
    assert "const [rows, setRows]" in body
    assert "const [filters, setFilters]" in body
    assert "const [filterValues, setFilterValues]" in body
    assert "const [editMode, setEditMode]" in body
    assert "const [selectedChartIds, setSelectedChartIds]" in body
    assert "const [addDialogPosition, setAddDialogPosition]" in body
    assert "FilterBar" in body
    assert "ChartGrid" in body
    assert "ElementWideChat" in body
    assert "AddChartDialog" in body


def test_chartjs_wrapper_does_not_absorb_dashboard_orchestration():
    body = _source()
    start = body.index("function ChartJS()")
    end = body.index("export {", start)
    segment = body[start:end]

    assert "const charts = normalizeChartsFromProps();" in segment
    assert "const filters = normalizeFiltersFromProps();" in segment
    assert "const dashboardId = normalizeDashboardIdFromProps();" in segment
    assert "const apiBase = normalizeApiBaseFromProps();" in segment
    assert "React.createElement(Dashboard, { charts, filters, dashboardId, apiBase })" in segment

    for marker in (
        "useState(",
        "useMemo(",
        "useEffect(",
        "handleFilterChange",
        "handleChartRemove",
        "handleRowsReorder",
        "handleOpenAddDialog",
        "handleAddFromDialog",
        "handleRemoveFilter",
        "EditModeToggle",
        "FilterBar",
        "ChartGrid",
    ):
        assert marker not in segment

    assert segment.count("props.") == 0
    assert segment.count("function normalize") == 0
    assert segment.count("function Dashboard(") == 0
    assert segment.count("React.createElement(Dashboard") == 1
    assert segment.count("function ChartJS()") == 1
    assert segment.strip().startswith("function ChartJS()")
    assert segment.strip().endswith("}")
    assert len(segment.splitlines()) < 10

    assert segment.index("function ChartJS()") < segment.index("const charts = normalizeChartsFromProps();")
    assert segment.index("const charts = normalizeChartsFromProps();") < segment.index(
        "const filters = normalizeFiltersFromProps();"
    )
    assert segment.index("const filters = normalizeFiltersFromProps();") < segment.index(
        "const dashboardId = normalizeDashboardIdFromProps();"
    )
    assert segment.index("const dashboardId = normalizeDashboardIdFromProps();") < segment.index(
        "const apiBase = normalizeApiBaseFromProps();"
    )
    assert segment.index("const apiBase = normalizeApiBaseFromProps();") < segment.index(
        "return /* @__PURE__ */ React.createElement(Dashboard, { charts, filters, dashboardId, apiBase });"
    )

    assert "function normalizeChartsFromProps()" in body
    assert "function normalizeFiltersFromProps()" in body
    assert "function normalizeDashboardIdFromProps()" in body
    assert "function normalizeApiBaseFromProps()" in body
    assert body.count("function normalize") == 4
    assert body.count("function normalizeChartsFromProps()") == 1
    assert body.count("function normalizeFiltersFromProps()") == 1
    assert body.count("function normalizeDashboardIdFromProps()") == 1
    assert body.count("function normalizeApiBaseFromProps()") == 1
    assert body.count("const charts = normalizeChartsFromProps();") == 1
    assert body.count("const filters = normalizeFiltersFromProps();") == 1
    assert body.count("const dashboardId = normalizeDashboardIdFromProps();") == 1
    assert body.count("const apiBase = normalizeApiBaseFromProps();") == 1
    assert (
        body.count("return /* @__PURE__ */ React.createElement(Dashboard, { charts, filters, dashboardId, apiBase });")
        == 1
    )

    assert (
        'return props.charts || (props.config ? [{ id: "chart-0", title: props.title || "", config: props.config, filteredBy: [] }] : []);'
        in body
    )
    assert "return props.filters || [];" in body
    assert 'return props.dashboardId || "dashboard-0";' in body
    assert 'return props.apiBase || "";' in body
    assert body.count("props.charts") >= 1
    assert body.count("props.filters") >= 1
    assert body.count("props.dashboardId") >= 1
    assert body.count("props.apiBase") >= 1
    assert body.count("props.config") >= 1
    assert body.count("props.title") >= 1

    assert (
        body.index("function Dashboard(")
        < body.index("function normalizeChartsFromProps()")
        < body.index("function ChartJS()")
        < body.index("export {")
    )
    assert (
        body.index("function normalizeChartsFromProps()")
        < body.index("function normalizeFiltersFromProps()")
        < body.index("function normalizeDashboardIdFromProps()")
        < body.index("function normalizeApiBaseFromProps()")
        < body.index("function ChartJS()")
    )
    assert body.index(
        'return props.charts || (props.config ? [{ id: "chart-0", title: props.title || "", config: props.config, filteredBy: [] }] : []);'
    ) < body.index("function ChartJS()")
    assert body.index("return props.filters || [];") < body.index("function ChartJS()")
    assert body.index('return props.dashboardId || "dashboard-0";') < body.index("function ChartJS()")
    assert body.index('return props.apiBase || "";') < body.index("function ChartJS()")
    assert body.index("export {") < body.rindex("Dashboard,")
    assert body.index("export {") < body.rindex("normalizeChartsFromProps,")
    assert body.index("export {") < body.rindex("normalizeFiltersFromProps,")
    assert body.index("export {") < body.rindex("normalizeDashboardIdFromProps,")
    assert body.index("export {") < body.rindex("normalizeApiBaseFromProps,")
    assert body.index("export {") < body.rindex("ChartJS as default")

    assert body.count("function handle") > 0
    assert body.count("useState(") > segment.count("useState(")
    assert body.count("useMemo(") > segment.count("useMemo(")
    assert body.count("useEffect(") > segment.count("useEffect(")
    assert body.count("ChartGrid") > segment.count("ChartGrid")
    assert body.count("FilterBar") > segment.count("FilterBar")
    assert body.count("EditModeToggle") > segment.count("EditModeToggle")
    assert body.count("function Dashboard(") > segment.count("function Dashboard(")
    assert body.count("function normalize") > segment.count("function normalize")
    assert body.count("props.") > segment.count("props.")
    assert body.count("function handle") > segment.count("function handle")
    assert body.strip().endswith("};")
    assert len(body) > len(segment)
    assert len(body.splitlines()) > len(segment.splitlines())


def test_dashboard_keeps_orchestration_before_chartjs_wrapper():
    body = _source()
    assert body.index("function Dashboard(") < body.index("function ChartJS()")


def test_dashboard_initializes_rows_state():
    body = _dashboard_body()
    assert (
        "const [rows, setRows] = useState(() => initialCharts.map((c) => ({ id: `row-${c.id}`, chartIds: [c.id] })));"
        in body
    )


def test_dashboard_initial_rows_use_chart_ids():
    body = _dashboard_body()
    assert "chartIds: [c.id]" in body


def test_dashboard_initializes_filter_values_state():
    body = _dashboard_body()
    assert (
        "const [filterValues, setFilterValues] = useState(() => getInitialFilterValues(initialFilters, initialCharts));"
        in body
    )


def test_dashboard_initializes_edit_mode_false():
    body = _dashboard_body()
    assert "const [editMode, setEditMode] = useState(false);" in body


def test_dashboard_initializes_selected_chart_ids_empty():
    body = _dashboard_body()
    assert "const [selectedChartIds, setSelectedChartIds] = useState(/* @__PURE__ */ new Set());" in body


def test_dashboard_renders_edit_mode_toggle():
    body = _dashboard_body()
    assert "EditModeToggle" in body


def test_dashboard_renders_edit_mode_toggle_above_chart_grid():
    body = _dashboard_body()
    _assert_in_order(body, "EditModeToggle", "ChartGrid")


def test_dashboard_passes_toggle_handler():
    snippet = _dashboard_usage_snippet("EditModeToggle")
    assert "onToggle: handleToggleEditMode" in snippet


def test_dashboard_computes_filtered_configs():
    body = _dashboard_body()
    assert "const filteredConfigs = useMemo(() => {" in body
    assert "applyFilters(chart.config, chart.filteredBy || [], filterValues, effectiveFilters)" in body


def test_dashboard_renders_chart_grid():
    body = _dashboard_body()
    assert "ChartGrid" in body
    assert "React.createElement(" in body


def test_dashboard_passes_rows_to_chart_grid():
    snippet = _dashboard_usage_snippet("ChartGrid")
    assert "rows" in snippet


def test_dashboard_passes_filtered_configs_to_chart_grid():
    snippet = _dashboard_usage_snippet("ChartGrid", width=520)
    assert "filteredConfigs" in snippet
    assert "onCardClick: handleCardClick" in snippet
    assert "onOpenAddDialog: handleOpenAddDialog" in snippet


def test_dashboard_passes_edit_mode_to_chart_grid():
    snippet = _dashboard_usage_snippet("ChartGrid")
    assert "editMode" in snippet


def test_dashboard_passes_selected_chart_ids_to_chart_grid():
    snippet = _dashboard_usage_snippet("ChartGrid")
    assert "selectedChartIds" in snippet


def test_dashboard_defines_card_click_handler():
    body = _dashboard_body()
    assert "function handleCardClick(id)" in body


def test_dashboard_card_click_toggles_selection():
    body = _dashboard_body()
    click_pos = body.index("function handleCardClick(id)")
    segment = body[click_pos : click_pos + 320]
    assert "setSelectedChartIds((prev) => {" in segment
    assert "if (next.has(id))" in segment
    assert "next.delete(id);" in segment
    assert "next.add(id);" in segment


def test_element_wide_chat_component_declared():
    assert "function ElementWideChat(" in _source()


def test_element_wide_chat_rendered_when_edit_mode_true():
    body = _dashboard_body()
    _assert_in_order(body, "ChartGrid", "editMode &&", "ElementWideChat")


def test_element_wide_chat_rendered_below_chart_grid():
    body = _dashboard_body()
    assert body.index("ChartGrid") < body.index("ElementWideChat")


def test_element_wide_chat_accepts_required_props():
    sig = _component_signature("ElementWideChat")
    for prop in ("dashboardId", "apiBase", "selectedChartIds", "charts", "filters"):
        assert prop in sig


def test_element_wide_chat_receives_dashboard_props():
    snippet = _dashboard_usage_snippet("ElementWideChat", width=520)
    for prop in ("dashboardId", "apiBase", "selectedChartIds", "charts", "filters"):
        assert prop in snippet


def test_element_wide_chat_has_loading_and_error_state():
    body = _element_wide_chat_body()
    assert "const [chatLoading, setChatLoading] = useState(false);" in body
    assert "const [chatError, setChatError] = useState(null);" in body


def test_element_wide_chat_send_disabled_when_loading():
    body = _element_wide_chat_body()
    _assert_in_order(body, "const canSend =", "chatLoading", "instruction.trim().length > 0", "disabled: !canSend")


def test_element_wide_chat_sets_loading_true_and_clears_error_on_send():
    body = _element_wide_chat_body()
    submit_pos = body.index("async function handleSend()")
    submit = body[submit_pos : submit_pos + 160]
    assert "setChatLoading(true);" in submit
    assert "setChatError(null);" in submit


def test_element_wide_chat_posts_to_chart_action_endpoint():
    body = _element_wide_chat_body()
    assert "fetch(`${apiBase}/chart/action`, {" in body
    assert 'method: "POST"' in body


def test_element_wide_chat_updates_charts_when_returned():
    body = _element_wide_chat_body()
    assert 'if (data.action === "edit") {' in body
    assert "setCharts(" in body
    assert 'if (data.action === "add") {' in body


def test_element_wide_chat_updates_filters_when_returned():
    body = _element_wide_chat_body()
    assert 'if (data.action === "filter") {' in body
    assert "setFilters((prev) => {" in body
    assert "setFilterValues((prev) => {" in body


def test_element_wide_chat_resets_loading_in_finally():
    body = _element_wide_chat_body()
    assert "finally {" in body
    assert "setChatLoading(false);" in body


def test_chart_card_component_declared():
    assert "function ChartCard(" in _source()


def test_chart_card_accepts_filtered_config_prop():
    assert "filteredConfig" in _chart_card_sig()


def test_chart_card_renders_chart_canvas():
    body = _chart_card_body()
    assert "ChartCanvas" in body


def test_chart_card_passes_filtered_config_to_canvas():
    body = _chart_card_body()
    assert "config: filteredConfig" in body


def test_chart_canvas_component_declared():
    assert "function ChartCanvas(" in _source()


def test_chart_canvas_uses_use_effect():
    assert "useEffect(" in _chart_canvas_body()


def test_chart_canvas_use_effect_depends_on_config():
    body = _chart_canvas_body()
    _assert_in_order(body, "useEffect(() => {", "return () => {", "}, [config]")


def test_chart_canvas_constructs_chart_with_render_options():
    body = _chart_canvas_body()
    assert "const renderOptions = {" in body
    assert "maintainAspectRatio: false" in body
    assert "new window.Chart(canvasRef.current, {" in body
    assert "options: renderOptions" in body


def test_chart_canvas_resizes_after_chart_creation():
    body = _chart_canvas_body()
    assert "chartRef.current.resize()" in body


def test_chart_canvas_wraps_canvas_in_fixed_height_container():
    body = _chart_canvas_body()
    assert 'height: "320px"' in body
    assert 'height: "100%"' in body


def test_add_chart_dialog_signature_includes_position():
    assert "position" in _add_dialog_sig()
