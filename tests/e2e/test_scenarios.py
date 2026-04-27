"""E2E test scenarios for the Analytics Agent API.

Tests run against the FastAPI app via TestClient, mocking only the
LLM / Celery boundaries. Auth uses LDAP_MOCK + OTP_MOCK env flags.
"""

import json
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

from analytics_agent_api.main import app
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessageChunk

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

_THREAD_ID = "550e8400-e29b-41d4-a716-446655440000"
_MSG_ID = "7dc53df5-703e-49b3-8670-b1c468f47f1d"
_DASHBOARD_ID = f"{_THREAD_ID}-{_MSG_ID}"

_MOCK_ENV = {"LDAP_MOCK": "true", "OTP_MOCK": "true", "APP_ENV": "test", "AUTH_USERS_JSON": ""}

_CHART_CONFIG = {
    "type": "bar",
    "data": {"labels": ["Jan", "Feb", "Mar"], "datasets": [{"label": "Sales", "data": [10, 20, 30]}]},
    "options": {},
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _get_session_cookie(client: TestClient) -> str:
    """Run the full mock auth flow and return the session auth_token cookie value."""
    with patch.dict("os.environ", _MOCK_ENV):
        r1 = client.post("/auth/ldap", json={"id": "alice", "password": "secret"})
    assert r1.status_code == 200, r1.text
    pre_auth_token = r1.json()["pre_auth_token"]

    with patch.dict("os.environ", _MOCK_ENV):
        r2 = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token, "otp": "123456"})
    assert r2.status_code == 200, r2.text
    return r2.cookies["auth_token"]


def _parse_sse(raw: bytes) -> list[dict]:
    """Parse SSE response body into a list of JSON event dicts."""
    events = []
    for line in raw.decode().splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


def _fake_chart_output(reanalysis: bool = False) -> ChartOutput:
    return ChartOutput(
        should_render=True,
        needs_reanalysis=reanalysis,
        charts=[ChartItem(title="Test Chart", config=_CHART_CONFIG, filtered_by=[])],
        filters=[],
    )


# ---------------------------------------------------------------------------
# 1. Infrastructure
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_returns_ok(self):
        """GET /health returns 200 with ok=true."""
        client = _make_client()
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json() == {"ok": True}


# ---------------------------------------------------------------------------
# 2. Auth flow
# ---------------------------------------------------------------------------


class TestAuthFlow:
    def test_ldap_mock_returns_pre_auth_token(self):
        """LDAP mock accepts non-empty credentials and returns a pre_auth_token."""
        client = _make_client()
        with patch.dict("os.environ", _MOCK_ENV):
            r = client.post("/auth/ldap", json={"id": "alice", "password": "secret"})
        assert r.status_code == 200
        assert "pre_auth_token" in r.json()

    def test_ldap_rejects_empty_credentials(self):
        """Empty id or password returns 401."""
        client = _make_client()
        with patch.dict("os.environ", _MOCK_ENV):
            r_no_id = client.post("/auth/ldap", json={"id": "", "password": "secret"})
            r_no_pw = client.post("/auth/ldap", json={"id": "alice", "password": ""})
        assert r_no_id.status_code == 401
        assert r_no_pw.status_code == 401

    def test_ldap_with_user_store_validates_credentials(self):
        """When AUTH_USERS_JSON is set, only matching username+password succeeds."""
        client = _make_client()
        users_json = json.dumps(
            {"alice": {"name": "Alice", "password": "correct", "department_id": "eng", "role": "user"}}
        )
        env = {**_MOCK_ENV, "AUTH_USERS_JSON": users_json}
        with patch.dict("os.environ", env):
            ok = client.post("/auth/ldap", json={"id": "alice", "password": "correct"})
            fail = client.post("/auth/ldap", json={"id": "alice", "password": "wrong"})
        assert ok.status_code == 200
        assert fail.status_code == 401

    def test_otp_mock_sets_cookie_and_redirects(self):
        """OTP mock issues auth_token cookie and returns redirect URL."""
        client = _make_client()
        with patch.dict("os.environ", _MOCK_ENV):
            r1 = client.post("/auth/ldap", json={"id": "alice", "password": "secret"})
        token = r1.json()["pre_auth_token"]

        with patch.dict("os.environ", _MOCK_ENV):
            r2 = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "000000"})
        assert r2.status_code == 200
        assert "redirect" in r2.json()
        assert "auth_token" in r2.cookies

    def test_otp_rejects_expired_pre_auth_token(self):
        """A tampered / expired pre_auth_token returns 401 session_expired."""
        client = _make_client()
        with patch.dict("os.environ", _MOCK_ENV):
            r = client.post("/auth/otp", json={"pre_auth_token": "not.a.valid.jwt", "otp": "123456"})
        assert r.status_code == 401
        assert r.json()["detail"] == "session_expired"

    def test_full_auth_flow(self):
        """Full happy path: LDAP → OTP → cookie set → redirect URL."""
        client = _make_client()
        cookie = _get_session_cookie(client)
        assert len(cookie) > 20


# ---------------------------------------------------------------------------
# 3. Chat — sync
# ---------------------------------------------------------------------------


class TestChatSync:
    def test_chat_returns_content(self):
        """POST /chat invokes LLMService and returns ChatResponse with content."""
        client = _make_client()
        with patch("analytics_agent_api.main._services") as mock_services:
            svc_mock = MagicMock()
            svc_mock.invoke.return_value = "Here is the analysis."
            mock_services.return_value = (svc_mock, MagicMock())

            r = client.post(
                "/chat",
                json={
                    "user_id": "user-1",
                    "thread_id": _THREAD_ID,
                    "messages": [{"role": "user", "content": "Show me sales data"}],
                },
            )
        assert r.status_code == 200
        assert r.json()["content"] == "Here is the analysis."

    def test_chat_passes_messages_to_service(self):
        """POST /chat forwards user_id, thread_id, and messages to LLMService.invoke."""
        client = _make_client()
        with patch("analytics_agent_api.main._services") as mock_services:
            svc_mock = MagicMock()
            svc_mock.invoke.return_value = "response"
            mock_services.return_value = (svc_mock, MagicMock())

            client.post(
                "/chat",
                json={
                    "user_id": "u1",
                    "thread_id": _THREAD_ID,
                    "messages": [{"role": "user", "content": "hello"}],
                },
            )
            call_kwargs = svc_mock.invoke.call_args
        assert call_kwargs.kwargs["user_id"] == "u1"
        assert call_kwargs.kwargs["thread_id"] == _THREAD_ID


# ---------------------------------------------------------------------------
# 4. Chat — streaming
# ---------------------------------------------------------------------------


class TestChatStream:
    def test_stream_returns_sse_content_type(self):
        """POST /chat/stream responds with text/event-stream content type."""
        client = _make_client()

        async def _gen():
            yield AIMessageChunk(content="hello")

        with patch("analytics_agent_api.main._services") as mock_services:
            stream_svc = MagicMock()
            stream_svc.astream = MagicMock(return_value=_gen())
            mock_services.return_value = (MagicMock(), stream_svc)

            r = client.post(
                "/chat/stream",
                json={
                    "user_id": "u1",
                    "thread_id": _THREAD_ID,
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )
        assert r.status_code == 200
        assert "text/event-stream" in r.headers["content-type"]

    def test_stream_emits_token_and_done_events(self):
        """Streamed response contains token events followed by a done signal."""
        client = _make_client()

        async def _gen():
            yield AIMessageChunk(content="chunk one")

        with patch("analytics_agent_api.main._services") as mock_services:
            stream_svc = MagicMock()
            stream_svc.astream = MagicMock(return_value=_gen())
            mock_services.return_value = (MagicMock(), stream_svc)

            r = client.post(
                "/chat/stream",
                json={
                    "user_id": "u1",
                    "thread_id": _THREAD_ID,
                    "messages": [{"role": "user", "content": "hello"}],
                },
            )

        events = _parse_sse(r.content)
        tokens = [e for e in events if "token" in e]
        done = [e for e in events if e.get("done")]
        assert tokens, "expected at least one token event"
        assert done, "expected done event"
        assert tokens[0]["token"] == "chunk one"

    def test_stream_error_emits_error_event(self):
        """When the agent throws, the stream emits an error+done event instead of crashing."""
        client = _make_client()

        async def _bad_gen():
            raise RuntimeError("boom")
            # pragma: unreachable — yield makes this an async generator
            yield  # noqa: unreachable

        with patch("analytics_agent_api.main._services") as mock_services:
            stream_svc = MagicMock()
            stream_svc.astream = MagicMock(return_value=_bad_gen())
            mock_services.return_value = (MagicMock(), stream_svc)

            r = client.post(
                "/chat/stream",
                json={
                    "user_id": "u1",
                    "thread_id": _THREAD_ID,
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )

        events = _parse_sse(r.content)
        error_events = [e for e in events if "error" in e]
        assert error_events, "expected error event on exception"
        assert events[-1].get("done"), "error event must have done=true"


# ---------------------------------------------------------------------------
# 5. Chart actions
# ---------------------------------------------------------------------------


class TestChartAction:
    _BASE: ClassVar[dict] = {
        "dashboard_id": _DASHBOARD_ID,
        "instruction": "make the bars blue",
        "current_configs": [{"id": "chart-1", "config": _CHART_CONFIG}],
        "filters": [],
    }

    def test_edit_action_returns_results(self):
        """force_action=edit returns ChartActionEditResponse with updated config."""
        client = _make_client()
        with patch("analytics_agent_api.main.generate_chart_config", new=AsyncMock(return_value=_fake_chart_output())):
            r = client.post("/chart/action", json={**self._BASE, "force_action": "edit"})
        assert r.status_code == 200
        body = r.json()
        assert body["action"] == "edit"
        assert len(body["results"]) == 1
        assert body["results"][0]["id"] == "chart-1"

    def test_add_action_returns_new_chart(self):
        """force_action=add returns ChartActionAddResponse with a new chart id."""
        client = _make_client()
        with patch("analytics_agent_api.main.generate_chart_config", new=AsyncMock(return_value=_fake_chart_output())):
            r = client.post(
                "/chart/action",
                json={**self._BASE, "force_action": "add", "instruction": "add a line chart for revenue"},
            )
        assert r.status_code == 200
        body = r.json()
        assert body["action"] == "add"
        assert "id" in body
        assert len(body["id"]) > 0

    def test_filter_action_returns_new_filters(self):
        """force_action=filter returns ChartActionFilterResponse."""
        client = _make_client()
        with patch("analytics_agent_api.main.generate_chart_config", new=AsyncMock(return_value=_fake_chart_output())):
            r = client.post(
                "/chart/action",
                json={**self._BASE, "force_action": "filter", "instruction": "add a month filter"},
            )
        assert r.status_code == 200
        assert r.json()["action"] == "filter"

    def test_intent_classification_dispatches_correctly(self):
        """Without force_action, the intent classifier routes to the right handler."""
        client = _make_client()
        with (
            patch(
                "analytics_agent_api.main.classify_chart_action_intent",
                new=AsyncMock(return_value="edit"),
            ),
            patch("analytics_agent_api.main.generate_chart_config", new=AsyncMock(return_value=_fake_chart_output())),
        ):
            r = client.post("/chart/action", json=self._BASE)
        assert r.status_code == 200
        assert r.json()["action"] == "edit"


# ---------------------------------------------------------------------------
# 6. Validation / error cases
# ---------------------------------------------------------------------------


class TestValidation:
    def test_invalid_dashboard_id_returns_400(self):
        """dashboard_id not matching UUID-UUID format returns 400."""
        client = _make_client()
        with patch("analytics_agent_api.main.generate_chart_config", new=AsyncMock(return_value=_fake_chart_output())):
            r = client.post(
                "/chart/action",
                json={
                    "dashboard_id": "not-a-valid-id",
                    "instruction": "edit",
                    "current_configs": [],
                    "filters": [],
                    "force_action": "edit",
                },
            )
        assert r.status_code == 400
        assert "dashboard_id" in r.json()["detail"].lower()

    def test_chart_action_timeout_returns_504(self):
        """When generate_chart_config times out, the endpoint returns 504."""
        client = _make_client()

        async def _timeout(*_, **__):
            raise TimeoutError("too slow")

        with patch("analytics_agent_api.main.generate_chart_config", new=_timeout):
            r = client.post(
                "/chart/action",
                json={
                    "dashboard_id": _DASHBOARD_ID,
                    "instruction": "edit",
                    "current_configs": [{"id": "c1", "config": _CHART_CONFIG}],
                    "filters": [],
                    "force_action": "edit",
                },
            )
        assert r.status_code == 504
