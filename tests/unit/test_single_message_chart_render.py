"""Tests for Epic 6.1 — Single-Message Chart Rendering.

The chart CustomElement must be attached to the streaming `answer` message
(answer.elements = [element]; await answer.update()) rather than sent as a
separate cl.Message after the stream completes.
"""

from pathlib import Path

APP_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/app.py"


def _source() -> str:
    return APP_PATH.read_text()


def _relay_body() -> str:
    src = _source()
    start = src.index("async def _relay_user_query(")
    # next top-level async def after _relay_user_query
    end = src.index("\nasync def on_message(", start)
    return src[start:end]


# ---------------------------------------------------------------------------
# Element is attached to the answer message, not sent as a new cl.Message
# ---------------------------------------------------------------------------


def test_chart_element_attached_via_answer_elements():
    body = _relay_body()
    assert "answer.elements = [element]" in body


def test_chart_element_flushed_via_answer_update():
    body = _relay_body()
    assert "await answer.update()" in body


def test_chart_element_not_sent_as_separate_cl_message():
    """No cl.Message(...).send() call should appear in the chart-rendering block."""
    body = _relay_body()
    # Locate the chart rendering block (starts after 'if chartjs_events or filter_events:')
    render_start = body.index("if chartjs_events or filter_events:")
    render_block = body[render_start : render_start + 600]
    assert "cl.Message(" not in render_block


def test_element_assigned_before_update():
    """answer.elements assignment must precede the await answer.update() call."""
    body = _relay_body()
    assign_pos = body.index("answer.elements = [element]")
    update_pos = body.index("await answer.update()", assign_pos)
    assert update_pos > assign_pos


# ---------------------------------------------------------------------------
# CustomElement props shape
# ---------------------------------------------------------------------------


def test_custom_element_name_is_chartjs():
    body = _relay_body()
    assert 'name="ChartJS"' in body


def test_custom_element_has_dashboard_id_prop():
    body = _relay_body()
    assert '"dashboardId"' in body


def test_custom_element_has_charts_prop():
    body = _relay_body()
    assert '"charts"' in body


def test_custom_element_has_filters_prop():
    body = _relay_body()
    assert '"filters"' in body


def test_custom_element_has_api_base_prop():
    body = _relay_body()
    assert '"apiBase"' in body


def test_dashboard_id_built_from_thread_and_answer_id():
    body = _relay_body()
    # dashboard_id must combine thread_id and answer.id
    assert "answer.id" in body
    assert "dashboard_id" in body


def test_custom_element_props_are_built_in_single_literal():
    body = _relay_body()
    assert "props={" in body
    for prop in (
        '"dashboardId": dashboard_id',
        '"charts": charts',
        '"filters": filters',
        '"apiBase": CHAT_API_BASE',
    ):
        assert prop in body


def test_custom_element_props_keep_expected_order():
    body = _relay_body()
    props_start = body.index("props={")
    props_block = body[props_start : props_start + 220]
    assert (
        props_block.index("dashboardId")
        < props_block.index("charts")
        < props_block.index("filters")
        < props_block.index("apiBase")
    )


def test_chart_and_filter_payloads_are_computed_before_custom_element():
    body = _relay_body()
    assert body.index("charts = [") < body.index("filters = [") < body.index("cl.CustomElement(")


def test_custom_element_contract_stays_attached_to_answer_message_flow():
    body = _relay_body()
    assert (
        body.index("cl.CustomElement(")
        < body.index("answer.elements = [element]")
        < body.index("await answer.update()")
    )


def test_custom_element_uses_chartjs_name_with_dashboard_payload():
    body = _relay_body()
    element_start = body.index("cl.CustomElement(")
    element_block = body[element_start : element_start + 260]
    assert 'name="ChartJS"' in element_block
    assert "props={" in element_block
    assert "dashboardId" in element_block
    assert "charts" in element_block
    assert "filters" in element_block
    assert "apiBase" in element_block


def test_custom_element_does_not_use_legacy_single_chart_props_in_app_py():
    body = _relay_body()
    element_start = body.index("cl.CustomElement(")
    element_block = body[element_start : element_start + 260]
    assert '"config"' not in element_block
    assert '"title"' not in element_block
    assert "config:" not in element_block
    assert "title:" not in element_block


def test_backend_keeps_multi_chart_contract_while_frontend_handles_legacy_shim():
    body = _relay_body()
    assert "charts = [" in body
    assert "filters = [" in body
    assert 'name="ChartJS"' in body
    assert '"config"' not in body[body.index("cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert '"title"' not in body[body.index("cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert "dashboardId" in body
    assert "charts" in body
    assert "filters" in body
    assert "apiBase" in body
    assert body.index("charts = [") < body.index("cl.CustomElement(")
    assert body.index("filters = [") < body.index("cl.CustomElement(")
    assert body.index("cl.CustomElement(") < body.index("answer.elements = [element]")
    assert body.index("answer.elements = [element]") < body.index("await answer.update()")


def test_chart_payload_keeps_filtered_by_field_for_filter_linkage():
    body = _relay_body()
    assert '"filteredBy": ev.get("filtered_by") or []' in body


def test_filter_payload_keeps_filter_id_prefixing_for_dashboard_linkage():
    body = _relay_body()
    assert 'filters = [{"id": f"filter-{i}", **ev.get("filter", {})} for i, ev in enumerate(filter_events)]' in body


def test_chart_payload_keeps_chart_id_prefixing_for_dashboard_linkage():
    body = _relay_body()
    assert '"id": f"chart-{i}"' in body
    assert "for i, ev in enumerate(chartjs_events)" in body


def test_chart_payload_keeps_title_and_config_inside_charts_array_only():
    body = _relay_body()
    charts_start = body.index("charts = [")
    charts_block = body[charts_start : body.index("filters = [", charts_start)]
    assert '"title": ev.get("title", "")' in charts_block
    assert '"config": ev.get("config", {})' in charts_block
    element_block = body[body.index("cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert '"title"' not in element_block
    assert '"config"' not in element_block


def test_custom_element_props_do_not_bypass_dashboard_id_variable():
    body = _relay_body()
    assert "dashboard_id =" in body
    assert body.index("dashboard_id =") < body.index('"dashboardId": dashboard_id')


def test_app_py_contract_remains_backend_wiring_only():
    body = _relay_body()
    element_block = body[body.index("cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert "filteredBy" not in element_block
    assert "getInitialFilterValues" not in element_block
    assert "normalizeChartsFromProps" not in element_block
    assert "normalizeFiltersFromProps" not in element_block
    assert "normalizeDashboardIdFromProps" not in element_block
    assert "normalizeApiBaseFromProps" not in element_block
    assert "props.config" not in element_block
    assert "props.title" not in element_block
    assert 'name="ChartJS"' in element_block
    assert "dashboardId" in element_block
    assert "charts" in element_block
    assert "filters" in element_block
    assert "apiBase" in element_block
    assert "answer.elements = [element]" in body
    assert "await answer.update()" in body
    assert body.index("cl.CustomElement(") < body.index("answer.elements = [element]")
    assert body.index("answer.elements = [element]") < body.index("await answer.update()")


def test_chart_payload_and_filter_payload_are_both_list_comprehensions():
    body = _relay_body()
    assert "charts = [" in body
    assert "for i, ev in enumerate(chartjs_events)" in body
    assert "filters = [" in body
    assert "for i, ev in enumerate(filter_events)" in body


def test_custom_element_contract_stays_multi_chart_even_with_filter_events_present():
    body = _relay_body()
    render_start = body.index("if chartjs_events or filter_events:")
    render_block = body[render_start : render_start + 900]
    assert 'name="ChartJS"' in render_block
    assert "charts = [" in render_block
    assert "filters = [" in render_block
    assert (
        '"config"'
        not in render_block[render_block.index("cl.CustomElement(") : render_block.index("answer.elements = [element]")]
    )
    assert (
        '"title"'
        not in render_block[render_block.index("cl.CustomElement(") : render_block.index("answer.elements = [element]")]
    )
    for prop in (
        '"dashboardId": dashboard_id',
        '"charts": charts',
        '"filters": filters',
        '"apiBase": CHAT_API_BASE',
    ):
        assert prop in render_block


def test_app_py_uses_chartjs_custom_element_as_transport_not_render_logic():
    body = _relay_body()
    element_block = body[body.index("cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert "function ChartJS(" not in element_block
    assert "function Dashboard(" not in element_block
    assert "render(" not in element_block
    assert "createRoot(" not in element_block
    assert "props.config" not in element_block
    assert "props.title" not in element_block
    assert 'name="ChartJS"' in element_block
    assert "props={" in element_block
    assert "dashboardId" in element_block
    assert "charts" in element_block
    assert "filters" in element_block
    assert "apiBase" in element_block


def test_backend_chart_payload_keeps_filter_linkage_ready_for_frontend_helpers():
    body = _relay_body()
    charts_block = body[body.index("charts = [") : body.index("filters = [")]
    assert '"filteredBy": ev.get("filtered_by") or []' in charts_block
    assert '"config": ev.get("config", {})' in charts_block
    assert '"title": ev.get("title", "")' in charts_block
    assert '"id": f"chart-{i}"' in charts_block
    assert "for i, ev in enumerate(chartjs_events)" in charts_block
    assert body.index("charts = [") < body.index("filters = [")


def test_backend_filter_payload_keeps_linkage_ready_for_frontend_helpers():
    body = _relay_body()
    filters_block = body[body.index("filters = [") : body.index("element = cl.CustomElement(")]
    assert (
        'filters = [{"id": f"filter-{i}", **ev.get("filter", {})} for i, ev in enumerate(filter_events)]'
        in filters_block
    )
    assert "for i, ev in enumerate(filter_events)" in filters_block
    assert body.index("filters = [") < body.index("element = cl.CustomElement(")


def test_backend_mount_block_uses_only_dashboard_level_prop_names():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for prop_name in ("dashboardId", "charts", "filters", "apiBase"):
        assert prop_name in element_block
    for forbidden in ("config", "title", "filteredBy"):
        assert f'"{forbidden}"' not in element_block
        assert f"{forbidden}:" not in element_block


def test_backend_mount_block_preserves_dashboard_level_prop_order():
    body = _relay_body()
    element_block = body[body.index("props={") : body.index("},", body.index("props={"))]
    assert (
        element_block.index("dashboardId")
        < element_block.index("charts")
        < element_block.index("filters")
        < element_block.index("apiBase")
    )


def test_backend_mount_block_isolated_from_legacy_frontend_shim_details():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for marker in (
        "normalizeChartsFromProps",
        "normalizeFiltersFromProps",
        "normalizeDashboardIdFromProps",
        "normalizeApiBaseFromProps",
        "props.config",
        "props.title",
        "chart-0",
        "dashboard-0",
    ):
        assert marker not in element_block


def test_backend_payload_builders_stay_before_mount_block():
    body = _relay_body()
    assert body.index("charts = [") < body.index("filters = [") < body.index("element = cl.CustomElement(")
    assert (
        body.index("element = cl.CustomElement(")
        < body.index("answer.elements = [element]")
        < body.index("await answer.update()")
    )


def test_backend_chart_payload_preserves_filter_linkage_fields_only_inside_charts_data():
    body = _relay_body()
    charts_block = body[body.index("charts = [") : body.index("filters = [")]
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert '"filteredBy": ev.get("filtered_by") or []' in charts_block
    assert '"filteredBy"' not in element_block
    assert "filteredBy:" not in element_block


def test_backend_filter_payload_preserves_filter_objects_before_mount():
    body = _relay_body()
    filters_block = body[body.index("filters = [") : body.index("element = cl.CustomElement(")]
    assert '**ev.get("filter", {})' in filters_block
    assert "filter_events" in filters_block
    assert body.index("filters = [") < body.index("element = cl.CustomElement(")


def test_backend_chartjs_mount_contract_matches_frontend_wrapper_expectation_surface():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert 'name="ChartJS"' in element_block
    for prop in (
        '"dashboardId": dashboard_id',
        '"charts": charts',
        '"filters": filters',
        '"apiBase": CHAT_API_BASE',
    ):
        assert prop in element_block
    assert '"config"' not in element_block
    assert '"title"' not in element_block


def test_backend_mount_block_stays_transport_only_not_behavioral_shim():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for forbidden in (
        "getInitialFilterValues",
        "clampFilterValues",
        "deriveFilterDefinition",
        "applyFilters",
        "handleFilterChange",
        "handleRowsReorder",
    ):
        assert forbidden not in element_block


def test_backend_contract_for_chartjs_mount_remains_dashboard_level_even_when_empty_lists_possible():
    body = _relay_body()
    render_block = body[body.index("if chartjs_events or filter_events:") : body.index("await answer.update()")]
    assert "charts = [" in render_block
    assert "filters = [" in render_block
    assert 'name="ChartJS"' in render_block
    assert "dashboardId" in render_block
    assert "charts" in render_block
    assert "filters" in render_block
    assert "apiBase" in render_block
    assert '"config"' not in render_block[render_block.index("element = cl.CustomElement(") :]
    assert '"title"' not in render_block[render_block.index("element = cl.CustomElement(") :]


def test_backend_chart_payload_preserves_enumerated_chart_ids_for_filter_matching():
    body = _relay_body()
    charts_block = body[body.index("charts = [") : body.index("filters = [")]
    assert '"id": f"chart-{i}"' in charts_block
    assert "enumerate(chartjs_events)" in charts_block


def test_backend_filter_payload_preserves_enumerated_filter_ids_for_filter_matching():
    body = _relay_body()
    filters_block = body[body.index("filters = [") : body.index("element = cl.CustomElement(")]
    assert '"id": f"filter-{i}"' in filters_block
    assert "enumerate(filter_events)" in filters_block


def test_backend_mount_block_keeps_chartjs_name_before_props_payload():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert element_block.index('name="ChartJS"') < element_block.index("props={")


def test_backend_chartjs_mount_block_avoids_frontend_entry_implementation_markers():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for forbidden in (
        "function ChartJS()",
        "function Dashboard(",
        "function FilterBar(",
        "function ChartGrid(",
        "render(<ChartJS",
        "createRoot(",
    ):
        assert forbidden not in element_block


def test_backend_chartjs_payload_flow_stays_mount_then_attach_then_update():
    body = _relay_body()
    mount_pos = body.index("element = cl.CustomElement(")
    attach_pos = body.index("answer.elements = [element]")
    update_pos = body.index("await answer.update()")
    assert mount_pos < attach_pos < update_pos


def test_backend_contract_exposes_multi_chart_payload_and_frontend_compat_shim_handles_legacy_shape():
    body = _relay_body()
    render_block = body[body.index("if chartjs_events or filter_events:") : body.index("await answer.update()")]
    assert "charts = [" in render_block
    assert "filters = [" in render_block
    assert 'name="ChartJS"' in render_block
    assert "dashboardId" in render_block
    assert "apiBase" in render_block
    element_block = render_block[render_block.index("element = cl.CustomElement(") :]
    assert '"config"' not in element_block
    assert '"title"' not in element_block
    assert '"filteredBy"' not in element_block
    assert '"charts": charts' in element_block
    assert '"filters": filters' in element_block


def test_backend_chart_payload_preserves_filter_linkage_vector_for_frontend_filtering():
    body = _relay_body()
    charts_block = body[body.index("charts = [") : body.index("filters = [")]
    assert '"filteredBy": ev.get("filtered_by") or []' in charts_block
    assert "chart_ids" not in charts_block


def test_backend_filter_linkage_payload_uses_filter_objects_not_parallel_arrays():
    body = _relay_body()
    filters_block = body[body.index("filters = [") : body.index("element = cl.CustomElement(")]
    assert '**ev.get("filter", {})' in filters_block
    assert "filter_ids" not in filters_block
    assert "filter_labels" not in filters_block


def test_backend_mount_contract_exposes_only_dashboard_surface_names():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert "dashboardId" in element_block
    assert "charts" in element_block
    assert "filters" in element_block
    assert "apiBase" in element_block
    for forbidden in ("current_configs", "filtered_by", "chart_ids", "force_action"):
        assert forbidden not in element_block


def test_backend_mount_contract_is_ready_for_generated_chartjs_artifact_loading():
    body = _relay_body()
    render_block = body[body.index("if chartjs_events or filter_events:") : body.index("await answer.update()")]
    assert 'name="ChartJS"' in render_block
    assert "cl.CustomElement(" in render_block
    assert "answer.elements = [element]" in render_block
    assert "await answer.update()" in body


def test_backend_mount_contract_preserves_dashboard_id_even_when_thread_id_comes_from_fallback_context():
    body = _relay_body()
    assert 'cl.user_session.get("thread_id") or cl.context.session.thread_id' in body
    assert "dashboard_id =" in body
    assert body.index('cl.user_session.get("thread_id") or cl.context.session.thread_id') < body.index("dashboard_id =")
    assert body.index("dashboard_id =") < body.index('"dashboardId": dashboard_id')


def test_backend_mount_contract_preserves_chart_and_filter_arrays_before_transport_attach():
    body = _relay_body()
    assert (
        body.index("charts = [")
        < body.index("filters = [")
        < body.index("element = cl.CustomElement(")
        < body.index("answer.elements = [element]")
    )


def test_backend_mount_transport_block_excludes_frontend_compat_defaults():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for forbidden in ("chart-0", "dashboard-0", "props.config", "props.title"):
        assert forbidden not in element_block


def test_backend_chartjs_transport_block_remains_small_surface_contract():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert 'name="ChartJS"' in element_block
    assert "props={" in element_block
    assert element_block.count("dashboardId") == 1
    assert element_block.count("charts") >= 1
    assert element_block.count("filters") >= 1
    assert element_block.count("apiBase") == 1
    assert "filteredBy" not in element_block
    assert "config" not in element_block
    assert "title" not in element_block


def test_backend_filter_linkage_payload_remains_chart_embedded_not_mount_embedded():
    body = _relay_body()
    charts_block = body[body.index("charts = [") : body.index("filters = [")]
    mount_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert '"filteredBy": ev.get("filtered_by") or []' in charts_block
    assert "filteredBy" not in mount_block


def test_backend_mount_block_keeps_props_dict_inline_with_element_creation():
    body = _relay_body()
    element_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    assert "props={" in element_block
    assert "element = cl.CustomElement(" in element_block
    assert element_block.index('name="ChartJS"') < element_block.index("props={")


def test_backend_mount_contract_stays_separate_from_chart_action_request_fields():
    body = _relay_body()
    mount_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for forbidden in ("instruction", "current_configs", "force_action", "selectedChartIds"):
        assert forbidden not in mount_block


def test_backend_transport_and_frontend_compat_layers_remain_distinct():
    body = _relay_body()
    mount_block = body[body.index("element = cl.CustomElement(") : body.index("answer.elements = [element]")]
    for forbidden in (
        "normalizeChartsFromProps",
        "normalizeFiltersFromProps",
        "normalizeDashboardIdFromProps",
        "normalizeApiBaseFromProps",
        "applyFilters",
        "clampFilterValues",
    ):
        assert forbidden not in mount_block
