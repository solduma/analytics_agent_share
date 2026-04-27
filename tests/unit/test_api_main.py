from collections.abc import AsyncIterator

from analytics_agent_api.main import _match_chart_ids, _resolve_edit_chart_ids, app
from analytics_agent_core.state import (
    ChartActionAddResponse,
    ChartActionEditResponse,
    ChartActionFilterResponse,
    ChartActionRequest,
    ChatRequest,
    FilterDefinition,
)
from analytics_agent_worker.agent.worker import HitlArtifact, QueryArtifact, SuggestedQuestionsArtifact
from fastapi.testclient import TestClient

_VALID_THREAD_UUID = "550e8400-e29b-41d4-a716-446655440000"
_VALID_MSG_UUID = "7dc53df5-703e-49b3-8670-b1c468f47f1d"
_VALID_DASHBOARD_ID = f"{_VALID_THREAD_UUID}-{_VALID_MSG_UUID}"

_VALID_CHART_ACTION_BODY = {
    "dashboard_id": _VALID_DASHBOARD_ID,
    "instruction": "change to a line chart",
    "chart_ids": ["chart-0"],
    "current_configs": [{"id": "chart-0", "config": {"type": "bar", "data": {}}}],
    "filters": [],
}


def test_health_endpoint() -> None:
    """Epic 1 E2E: GET /health returns 200, confirming the app boots with jwt.py imported."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_chart_action_route_registered(monkeypatch) -> None:
    """POST /chart/action is registered and returns a real edit response."""
    captured: dict[str, object] = {}

    async def fake_classify_chart_action_intent(**kwargs):
        captured["classify_kwargs"] = kwargs
        return "edit"

    async def fake_run_config_only_edit(chart_ids, configs_by_id, instruction, _llm_config):
        captured["chart_ids"] = chart_ids
        captured["configs_by_id"] = configs_by_id
        captured["instruction"] = instruction
        return ChartActionEditResponse(
            action="edit",
            results=[{"id": "chart-0", "config": {"type": "line"}, "title": "Revenue"}],
            reanalysis_triggered=False,
        )

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_config_only_edit", fake_run_config_only_edit)

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/chart/action", json=_VALID_CHART_ACTION_BODY)
    assert response.status_code == 200
    assert response.json() == {
        "action": "edit",
        "results": [{"id": "chart-0", "config": {"type": "line"}, "title": "Revenue"}],
        "reanalysis_triggered": False,
    }
    assert captured["instruction"] == "change to a line chart"
    assert captured["chart_ids"] == ["chart-0"]
    assert list(captured["configs_by_id"]) == ["chart-0"]
    classify_kwargs = captured["classify_kwargs"]
    assert classify_kwargs["instruction"] == "change to a line chart"
    assert len(classify_kwargs["current_configs"]) == 1
    assert classify_kwargs["current_configs"][0].id == "chart-0"
    assert classify_kwargs["filters"] == []
    assert classify_kwargs["llm_config"].model == "gpt-5.4-mini"
    assert set(response.json()) == {"action", "results", "reanalysis_triggered"}
    assert set(response.json()["results"][0]) == {"id", "config", "title"}
    assert response.json()["results"][0]["config"] == {"type": "line"}
    assert response.json()["results"][0]["title"] == "Revenue"
    assert response.json()["results"][0]["id"] == "chart-0"


def test_chart_action_request_none_chart_ids_omits_user_and_thread_id() -> None:
    """Null chart_ids requests all charts and the request model excludes user/thread identifiers."""
    req = ChartActionRequest(**{**_VALID_CHART_ACTION_BODY, "chart_ids": None})

    assert req.chart_ids is None
    assert req.dashboard_id == _VALID_DASHBOARD_ID
    assert req.instruction == "change to a line chart"
    assert [cfg.id for cfg in req.current_configs] == ["chart-0"]
    assert "user_id" not in req.model_fields_set
    assert "thread_id" not in req.model_fields_set


def test_chart_action_add_route_passes_dashboard_context(monkeypatch) -> None:
    """Valid dashboard_id requests preserve dashboard context through the add branch."""
    captured: dict[str, object] = {}

    async def fake_classify_chart_action_intent(**kwargs):
        captured["classify_kwargs"] = kwargs
        return "add"

    async def fake_run_add_chart(instruction, current_configs, filters, _llm_config):
        captured["instruction"] = instruction
        captured["current_configs"] = current_configs
        captured["filters"] = filters
        return ChartActionAddResponse(
            action="add",
            id="chart-abc123",
            title="New Chart",
            config={"type": "line"},
            filteredBy=[],
            newFilters=[],
            reanalysis_triggered=False,
        )

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_add_chart", fake_run_add_chart)

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/chart/action", json={**_VALID_CHART_ACTION_BODY, "dashboard_id": _VALID_DASHBOARD_ID})

    assert response.status_code == 200
    assert response.json() == {
        "action": "add",
        "id": "chart-abc123",
        "title": "New Chart",
        "config": {"type": "line"},
        "filteredBy": [],
        "newFilters": [],
        "reanalysis_triggered": False,
    }
    assert response.json().get("chartIds") is None
    assert captured["instruction"] == "change to a line chart"
    assert len(captured["current_configs"]) == 1
    assert captured["current_configs"][0].id == "chart-0"
    assert captured["filters"] == []
    assert captured["classify_kwargs"]["instruction"] == "change to a line chart"
    assert captured["classify_kwargs"]["current_configs"][0].id == "chart-0"
    assert captured["classify_kwargs"]["filters"] == []
    assert captured["classify_kwargs"]["llm_config"].model == "gpt-5.4-mini"


def test_chart_action_filter_route_preserves_dashboard_context(monkeypatch) -> None:
    """The filter branch keeps dashboard context and returns the serialized filter response."""
    captured: dict[str, object] = {}

    async def fake_classify_chart_action_intent(**kwargs):
        captured["classify_kwargs"] = kwargs
        return "filter"

    async def fake_run_add_filter(instruction, current_configs, filters, _llm_config):
        captured["instruction"] = instruction
        captured["current_configs"] = current_configs
        captured["filters"] = filters
        return ChartActionFilterResponse(action="filter", newFilters=[])

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_add_filter", fake_run_add_filter)

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/chart/action", json={**_VALID_CHART_ACTION_BODY, "dashboard_id": f"{_VALID_THREAD_UUID}-unknown"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "action": "filter",
        "id": None,
        "newFilters": [],
        "chartIds": [],
        "reanalysis_triggered": False,
    }
    assert response.json().get("title") is None
    assert response.json().get("config") is None
    assert response.json().get("filteredBy") is None
    assert captured["instruction"] == "change to a line chart"
    assert len(captured["current_configs"]) == 1
    assert captured["current_configs"][0].id == "chart-0"
    assert captured["filters"] == []
    assert captured["classify_kwargs"]["instruction"] == "change to a line chart"
    assert captured["classify_kwargs"]["current_configs"][0].id == "chart-0"
    assert captured["classify_kwargs"]["filters"] == []
    assert captured["classify_kwargs"]["llm_config"].model == "gpt-5.4-mini"


def test_chart_action_request_excludes_user_id_and_thread_id() -> None:
    """ChartActionRequest model has no user_id or thread_id fields."""
    fields = ChartActionRequest.model_fields
    assert "user_id" not in fields
    assert "thread_id" not in fields


def test_chart_action_request_chart_ids_optional(monkeypatch) -> None:
    """chart_ids may be omitted (null → target all charts)."""

    async def fake_classify_chart_action_intent(**_kwargs):
        return "edit"

    async def fake_run_config_only_edit(chart_ids, _configs_by_id, _instruction, _llm_config):
        assert chart_ids == ["chart-0"]
        return ChartActionEditResponse(action="edit", results=[], reanalysis_triggered=False)

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_config_only_edit", fake_run_config_only_edit)

    client = TestClient(app, raise_server_exceptions=False)
    body = {**_VALID_CHART_ACTION_BODY, "chart_ids": None}
    response = client.post("/chart/action", json=body)
    assert response.status_code == 200
    assert response.json() == {"action": "edit", "results": [], "reanalysis_triggered": False}


def test_chart_action_ownership_accepts_valid_dashboard_id(monkeypatch) -> None:
    """Valid dashboard_id (two UUIDs) passes format check and reaches the action handler."""

    async def fake_classify_chart_action_intent(**_kwargs):
        return "add"

    async def fake_run_add_chart(instruction, current_configs, filters, _llm_config):
        assert instruction == "change to a line chart"
        assert len(current_configs) == 1
        assert filters == []
        return ChartActionAddResponse(
            action="add",
            id="chart-abc123",
            title="New Chart",
            config={"type": "line"},
            filteredBy=[],
            newFilters=[],
            reanalysis_triggered=False,
        )

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_add_chart", fake_run_add_chart)

    client = TestClient(app, raise_server_exceptions=False)
    body = {**_VALID_CHART_ACTION_BODY, "dashboard_id": _VALID_DASHBOARD_ID}
    response = client.post("/chart/action", json=body)
    assert response.status_code == 200
    assert response.json()["action"] == "add"
    assert response.json()["id"] == "chart-abc123"


def test_chart_action_ownership_accepts_dashboard_id_with_unknown_message(monkeypatch) -> None:
    """dashboard_id of the form {uuid}-unknown (answer.id is None) passes format check."""

    async def fake_classify_chart_action_intent(**_kwargs):
        return "filter"

    async def fake_run_add_filter(_instruction, _current_configs, _filters, _llm_config):
        return ChartActionFilterResponse(action="filter", newFilters=[])

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", fake_classify_chart_action_intent)
    monkeypatch.setattr("analytics_agent_api.main._run_add_filter", fake_run_add_filter)

    client = TestClient(app, raise_server_exceptions=False)
    body = {**_VALID_CHART_ACTION_BODY, "dashboard_id": f"{_VALID_THREAD_UUID}-unknown"}
    response = client.post("/chart/action", json=body)
    assert response.status_code == 200
    assert response.json()["action"] == "filter"


def test_chart_action_route_not_found_on_get() -> None:
    """GET /chart/action is not registered (only POST is)."""
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/chart/action")
    assert response.status_code == 405


def test_chart_action_request_rejects_missing_required_fields() -> None:
    """POST /chart/action without required fields returns 422."""
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/chart/action", json={})
    assert response.status_code == 422


def test_resolve_edit_chart_ids_null_expands_to_all() -> None:
    """chart_ids=None resolves to every id in current_configs (edit path)."""
    configs = ChartActionRequest(
        dashboard_id=_VALID_DASHBOARD_ID,
        instruction="x",
        chart_ids=None,
        current_configs=[
            {"id": "chart-0", "config": {}},
            {"id": "chart-1", "config": {}},
            {"id": "chart-2", "config": {}},
        ],
    ).current_configs
    result = _resolve_edit_chart_ids(None, configs)
    assert result == ["chart-0", "chart-1", "chart-2"]


def test_resolve_edit_chart_ids_explicit_list_passthrough() -> None:
    """An explicit chart_ids list is returned unchanged regardless of current_configs."""
    configs = ChartActionRequest(
        dashboard_id=_VALID_DASHBOARD_ID,
        instruction="x",
        chart_ids=["chart-1"],
        current_configs=[
            {"id": "chart-0", "config": {}},
            {"id": "chart-1", "config": {}},
        ],
    ).current_configs
    assert _resolve_edit_chart_ids(["chart-1"], configs) == ["chart-1"]


def test_resolve_edit_chart_ids_empty_list_passthrough() -> None:
    """An empty chart_ids list is returned as-is (not expanded to all)."""
    configs = ChartActionRequest(
        dashboard_id=_VALID_DASHBOARD_ID,
        instruction="x",
        current_configs=[{"id": "chart-0", "config": {}}],
    ).current_configs
    assert _resolve_edit_chart_ids([], configs) == []


def test_match_chart_ids_logs_when_falling_back_to_all(caplog) -> None:
    """No label overlap logs an info message before linking the filter to all charts."""
    filter_def = FilterDefinition(
        id="filter-month",
        type="dropdown",
        label="Month",
        dimension="month",
        options=["All", "Mar"],
    )
    configs = ChartActionRequest(
        dashboard_id=_VALID_DASHBOARD_ID,
        instruction="x",
        current_configs=[
            {"id": "chart-0", "config": {"data": {"labels": ["Jan", "Feb"]}}},
            {"id": "chart-1", "config": {"data": {"labels": ["Q1", "Q2"]}}},
        ],
    ).current_configs

    with caplog.at_level("INFO"):
        result = _match_chart_ids(filter_def, configs)

    assert result == ["chart-0", "chart-1"]
    assert "_match_chart_ids: no label overlap for filter 'filter-month'; falling back to all 2 chart(s)" in caplog.text


def test_match_chart_ids_logs_when_falling_back_without_comparable_labels(caplog) -> None:
    """Charts without labels still use the legacy fallback path and remain linked to all charts."""
    filter_def = FilterDefinition(
        id="filter-month",
        type="dropdown",
        label="Month",
        dimension="month",
        options=["All", "Mar"],
    )
    configs = ChartActionRequest(
        dashboard_id=_VALID_DASHBOARD_ID,
        instruction="x",
        current_configs=[
            {"id": "chart-0", "config": {"data": {}}},
            {"id": "chart-1", "config": {}},
        ],
    ).current_configs

    with caplog.at_level("INFO"):
        result = _match_chart_ids(filter_def, configs)

    assert result == ["chart-0", "chart-1"]
    assert "_match_chart_ids: no label overlap for filter 'filter-month'; falling back to all 2 chart(s)" in caplog.text
    assert "_match_chart_ids: no comparable labels" not in caplog.text


def test_chart_action_ownership_rejects_malformed_dashboard_id() -> None:
    """dashboard_id that is not {uuid}-{something} returns 400."""
    client = TestClient(app, raise_server_exceptions=False)
    for bad in ["not-a-uuid", "", "abc", f"not-uuid-{_VALID_MSG_UUID}"]:
        body = {**_VALID_CHART_ACTION_BODY, "dashboard_id": bad}
        response = client.post("/chart/action", json=body)
        assert response.status_code == 400, f"expected 400 for dashboard_id={bad!r}, got {response.status_code}"


def test_chart_action_edit_response_shape() -> None:
    """ChartActionEditResponse validates correctly and discriminator is 'edit'."""
    resp = ChartActionEditResponse(
        action="edit",
        results=[{"id": "chart-0", "config": {"type": "line"}, "title": "Revenue"}],
        reanalysis_triggered=False,
    )
    assert resp.action == "edit"
    assert resp.results[0].id == "chart-0"
    assert resp.reanalysis_triggered is False


def test_chart_action_add_response_shape() -> None:
    """ChartActionAddResponse validates correctly and camelCase aliases work."""
    resp = ChartActionAddResponse(
        action="add",
        id="chart-abc123",
        title="New Chart",
        config={"type": "scatter"},
        filteredBy=["filter-region"],
        newFilters=[],
        reanalysis_triggered=False,
    )
    assert resp.action == "add"
    assert resp.id == "chart-abc123"
    assert resp.filtered_by == ["filter-region"]
    assert resp.new_filters == []


def test_chart_action_filter_response_shape() -> None:
    """ChartActionFilterResponse validates correctly; id is always None."""
    filter_def = FilterDefinition(
        id="filter-dept", type="dropdown", label="Department", dimension="dept", options=["All", "Eng"]
    )
    resp = ChartActionFilterResponse(action="filter", newFilters=[filter_def])
    assert resp.action == "filter"
    assert resp.id is None
    assert resp.reanalysis_triggered is False
    assert resp.new_filters[0].id == "filter-dept"


def test_chat_request_normalizes_blank_department_id() -> None:
    req = ChatRequest(
        user_id="user-1",
        thread_id="thread-1",
        department_id="   ",
        messages=[{"role": "user", "content": "hello"}],
    )

    assert req.department_id is None


def test_chat_passes_department_id_to_invoke(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            captured["messages"] = messages
            captured["user_id"] = user_id
            captured["thread_id"] = thread_id
            captured["department_id"] = department_id
            captured["allow_hitl"] = allow_hitl
            return "ok"

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "department_id": "agentic_ai",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"content": "ok"}
    assert captured["user_id"] == "user-1"
    assert captured["thread_id"] == "thread-1"
    assert captured["department_id"] == "agentic_ai"


def test_chat_stream_passes_none_department_id_to_astream(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[dict[str, object]]:
            captured["messages"] = messages
            captured["user_id"] = user_id
            captured["thread_id"] = thread_id
            captured["department_id"] = department_id
            yield {"message": {"content": "hello"}}

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "department_id": "   ",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert '"token": "hello"' in response.text
    assert '"done": true' in response.text
    assert captured["user_id"] == "user-1"
    assert captured["thread_id"] == "thread-1"
    assert captured["department_id"] is None


def test_chat_stream_masks_internal_errors(monkeypatch) -> None:
    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[dict[str, object]]:
            raise RuntimeError("database password leaked")
            yield {"message": {"content": "unreachable"}}

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert '"error": "Internal server error"' in response.text
    assert '"done": true' in response.text
    assert "database password leaked" not in response.text
    assert "RuntimeError" not in response.text


def test_chat_stream_relays_suggested_questions_events(monkeypatch) -> None:
    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[object]:
            yield SuggestedQuestionsArtifact(questions=["질문 1", "질문 2", "질문 3"])
            yield {"message": {"content": "hello"}}

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert '"type": "suggested_questions"' in response.text
    assert '"questions": ["질문 1", "질문 2", "질문 3"]' in response.text
    assert '"done": true' in response.text


def test_chat_stream_relays_hitl_events(monkeypatch) -> None:
    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[object]:
            _ = messages, user_id, thread_id, department_id
            yield HitlArtifact(
                stage="planner",
                request_id="req-123",
                question="아래 분석 계획으로 진행할까요?",
                plan_preview="1. route=report_agent",
                allowed_decisions=["approve", "reject"],
                plan_note={
                    "summary": "정보가 부족합니다.",
                    "required_inputs": ["데이터 출처"],
                    "clarifying_questions": ["어떤 기간인가요?"],
                },
            )

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert '"type": "hitl"' in response.text
    assert '"request_id": "req-123"' in response.text
    assert '"allowed_decisions": ["approve", "reject"]' in response.text
    assert '"plan_note": {"summary": "정보가 부족합니다."' in response.text
    assert '"done": true' in response.text


def test_chat_stream_relays_query_artifact_events(monkeypatch) -> None:
    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[object]:
            _ = messages, user_id, thread_id, department_id
            yield QueryArtifact(
                query={
                    "source": "rag",
                    "language": "sql",
                    "query_sql": "SELECT 1;",
                    "similarity_score": 0.91,
                    "rank": 1,
                }
            )
            yield {"message": {"content": "hello"}}

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    assert '"type": "query"' in response.text
    assert '"query_sql": "SELECT 1;"' in response.text
    assert '"done": true' in response.text


def test_chat_stream_uses_astream_resume_when_hitl_payload_exists(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class DummyService:
        def invoke(self, messages, *, user_id, thread_id, department_id, allow_hitl=False):
            return "unused"

        async def astream(self, messages, *, user_id, thread_id, department_id) -> AsyncIterator[object]:
            _ = messages, user_id, thread_id, department_id
            if False:
                yield {}

        async def astream_resume(self, *, user_id, thread_id, decision, request_id, edit_instruction):
            captured["user_id"] = user_id
            captured["thread_id"] = thread_id
            captured["decision"] = decision
            captured["request_id"] = request_id
            captured["edit_instruction"] = edit_instruction
            yield {"message": {"content": "resumed"}}

    monkeypatch.setattr(
        "analytics_agent_api.main._services",
        lambda: (DummyService(), DummyService()),
    )

    client = TestClient(app)
    response = client.post(
        "/chat/stream",
        json={
            "user_id": "user-1",
            "thread_id": "thread-1",
            "messages": [],
            "hitl": {"decision": "approve", "request_id": "req-123", "edit_instruction": ""},
        },
    )

    assert response.status_code == 200
    assert '"token": "resumed"' in response.text
    assert '"done": true' in response.text
    assert captured == {
        "user_id": "user-1",
        "thread_id": "thread-1",
        "decision": "approve",
        "request_id": "req-123",
        "edit_instruction": "",
    }
