"""Unit tests for packages/api/src/analytics_agent_api/auth/login_router.py."""

from unittest.mock import AsyncMock, MagicMock, patch

from analytics_agent_api.main import app
from analytics_agent_api.settings import get_api_setting_section
from fastapi.testclient import TestClient

_UI_URL: str = get_api_setting_section("auth").get("ui_url", "http://localhost:8001")

_ALICE = {"user_id": "alice", "username": "alice", "name": "alice", "department_id": "", "roles": []}

_OTP_SUCCESS = patch("analytics_agent_api.auth.login_router._call_otp_subprocess", return_value="0")
# write_session is async; mock it to return True so OTP tests don't need a real Redis
_SESSION_STORED = patch("analytics_agent_api.auth.login_router.write_session", new=AsyncMock(return_value=True))


def _mock_ldap(user_data: dict | None) -> MagicMock:
    """Return a mock LDAPClient whose authenticate() returns user_data."""
    m = MagicMock()
    m.authenticate.return_value = user_data
    return m


def _get_pre_auth_token(client: TestClient) -> str:
    """Obtain a pre-auth token by stubbing LDAP authentication."""
    with patch("analytics_agent_api.auth.login_router.ldap_client_from_config", return_value=_mock_ldap(_ALICE)):
        r = client.post("/auth/ldap", json={"id": "alice", "password": "secret"})
    return r.json()["pre_auth_token"]


def test_get_login_returns_html():
    """2.1: GET /login returns 200 with Content-Type: text/html."""
    client = TestClient(app)
    response = client.get("/login")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Log in" in response.text


def test_get_login_static_logo_returns_file():
    """Login static assets are served from the API route even though they are UI-owned."""
    client = TestClient(app)
    response = client.get("/login/static/logo.png")
    assert response.status_code == 200
    assert response.content


def test_ldap_returns_pre_auth_token_on_success():
    """2.2: POST /auth/ldap returns pre_auth_token when LDAP authenticates successfully."""
    client = TestClient(app)
    with patch("analytics_agent_api.auth.login_router.ldap_client_from_config", return_value=_mock_ldap(_ALICE)):
        response = client.post("/auth/ldap", json={"id": "alice", "password": "secret"})
    assert response.status_code == 200
    data = response.json()
    assert "pre_auth_token" in data
    assert isinstance(data["pre_auth_token"], str)
    assert len(data["pre_auth_token"]) > 10


def test_ldap_returns_401_when_authenticate_fails():
    """2.3: POST /auth/ldap returns 401 invalid_credentials when LDAP returns None."""
    client = TestClient(app, raise_server_exceptions=False)
    with patch("analytics_agent_api.auth.login_router.ldap_client_from_config", return_value=_mock_ldap(None)):
        r_bad_pw = client.post("/auth/ldap", json={"id": "alice", "password": "wrong"})
        r_unknown = client.post("/auth/ldap", json={"id": "nobody", "password": "pass"})
    assert r_bad_pw.status_code == 401
    assert r_bad_pw.json()["detail"] == "invalid_credentials"
    assert r_unknown.status_code == 401
    assert r_unknown.json()["detail"] == "invalid_credentials"


def test_otp_returns_redirect_and_sets_cookie():
    """2.4: POST /auth/otp returns redirect URL and sets auth_token cookie."""
    client = TestClient(app, raise_server_exceptions=False)
    token = _get_pre_auth_token(client)
    with _OTP_SUCCESS, _SESSION_STORED:
        response = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "123456"})
    assert response.status_code == 200
    assert response.json()["redirect"] == _UI_URL
    assert "auth_token" in response.cookies


def test_otp_returns_503_when_session_store_unavailable():
    """POST /auth/otp returns 503 if Redis cannot store the session."""
    client = TestClient(app, raise_server_exceptions=False)
    token = _get_pre_auth_token(client)
    with _OTP_SUCCESS, patch("analytics_agent_api.auth.login_router.write_session", new=AsyncMock(return_value=False)):
        response = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "123456"})
    assert response.status_code == 503
    assert response.json()["detail"] == "session_store_unavailable"


def test_otp_rejects_missing_or_expired_pre_auth_token():
    """2.5: POST /auth/otp returns 401 session_expired when pre-auth token is missing or expired."""
    client = TestClient(app, raise_server_exceptions=False)

    with _OTP_SUCCESS, _SESSION_STORED:
        r_missing = client.post("/auth/otp", json={"pre_auth_token": "", "otp": "123456"})
        with patch("analytics_agent_api.auth.jwt.time.time", return_value=1_000_000_000):
            from analytics_agent_api.auth.jwt import issue_pre_auth_jwt

            expired_token = issue_pre_auth_jwt({"user_id": "u1"})
        r_expired = client.post("/auth/otp", json={"pre_auth_token": expired_token, "otp": "123456"})

    assert r_missing.status_code == 401
    assert r_missing.json()["detail"] == "session_expired"
    assert r_expired.status_code == 401
    assert r_expired.json()["detail"] == "session_expired"


def test_otp_returns_otp_failed_when_subprocess_returns_6000():
    """2.6: POST /auth/otp returns 401 otp_failed when OTP subprocess returns '6000'."""
    client = TestClient(app, raise_server_exceptions=False)
    token = _get_pre_auth_token(client)
    with patch("analytics_agent_api.auth.login_router._call_otp_subprocess", return_value="6000"), _SESSION_STORED:
        response = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "wrong"})
    assert response.status_code == 401
    assert response.json()["detail"] == "otp_failed"


def test_otp_returns_system_error_on_unexpected_code():
    """2.7: POST /auth/otp returns 500 otp_system_error when subprocess returns unexpected code."""
    client = TestClient(app, raise_server_exceptions=False)
    token = _get_pre_auth_token(client)
    with patch("analytics_agent_api.auth.login_router._call_otp_subprocess", return_value="error"), _SESSION_STORED:
        response = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "123456"})
    assert response.status_code == 500
    assert response.json()["detail"] == "otp_system_error"


def test_verify_token_returns_claims_for_session_in_store():
    """GET /auth/verify returns user claims when the token is in the session store."""
    client = TestClient(app)
    with patch("analytics_agent_api.auth.login_router.read_session", new=AsyncMock(return_value=_ALICE)):
        r = client.get("/auth/verify", headers={"Authorization": "Bearer some-valid-token"})
    assert r.status_code == 200
    assert r.json() == _ALICE


def test_verify_token_returns_401_for_missing_header():
    """GET /auth/verify returns 401 when Authorization header is absent."""
    client = TestClient(app)
    r = client.get("/auth/verify")
    assert r.status_code == 401
    assert r.json()["detail"] == "missing_token"


def test_verify_token_returns_401_for_token_not_in_store():
    """GET /auth/verify returns 401 when the token has no session in Redis."""
    client = TestClient(app)
    with patch("analytics_agent_api.auth.login_router.read_session", new=AsyncMock(return_value=None)):
        r = client.get("/auth/verify", headers={"Authorization": "Bearer unknown-token"})
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid_token"


def test_client_ip_precedence():
    """2.8: _client_ip picks X-Forwarded-For first, falls back to client.host, then 127.0.0.1."""
    from unittest.mock import MagicMock

    from analytics_agent_api.auth.login_router import _client_ip
    from starlette.requests import Request

    req_fwd = MagicMock(spec=Request)
    req_fwd.headers = {"X-Forwarded-For": "10.0.0.1, 10.0.0.2"}
    req_fwd.client = MagicMock()
    req_fwd.client.host = "192.168.1.1"
    assert _client_ip(req_fwd) == "10.0.0.1"

    req_host = MagicMock(spec=Request)
    req_host.headers = {}
    req_host.client = MagicMock()
    req_host.client.host = "192.168.1.1"
    assert _client_ip(req_host) == "192.168.1.1"

    req_none = MagicMock(spec=Request)
    req_none.headers = {}
    req_none.client = None
    assert _client_ip(req_none) == "127.0.0.1"


def test_login_cookie_secure_flag():
    """2.10: cookie_secure=true sets the secure flag on the auth_token cookie."""
    client = TestClient(app, raise_server_exceptions=False)
    token = _get_pre_auth_token(client)
    with _OTP_SUCCESS, _SESSION_STORED:
        response = client.post("/auth/otp", json={"pre_auth_token": token, "otp": "123456"})
    assert response.status_code == 200
    assert "secure" in response.headers.get("set-cookie", "").lower()


def test_epic2_e2e_full_mock_login_flow():
    """Epic 2 E2E: full login flow — LDAP → pre-auth token → OTP → cookie + redirect."""
    client = TestClient(app, raise_server_exceptions=False)
    with (
        patch("analytics_agent_api.auth.login_router.ldap_client_from_config", return_value=_mock_ldap(_ALICE)),
        _OTP_SUCCESS,
        _SESSION_STORED,
    ):
        r1 = client.post("/auth/ldap", json={"id": "alice", "password": "pass"})
        assert r1.status_code == 200
        pre_auth_token = r1.json()["pre_auth_token"]

        r2 = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token, "otp": "123456"})
        assert r2.status_code == 200
        assert r2.json()["redirect"] == _UI_URL
        assert "auth_token" in r2.cookies


def test_epic4_e2e_real_otp_cli_success_and_failure_codes():
    """Epic 4 E2E: real OTP CLI path returns success/failure outcomes, not otp_system_error."""
    client = TestClient(app, raise_server_exceptions=False)
    pre_auth_token = _get_pre_auth_token(client)
    with _SESSION_STORED:
        success = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token, "otp": "123456"})
        failure = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token, "otp": "000000"})

    assert success.status_code == 200
    assert success.json()["redirect"] == _UI_URL
    assert "auth_token" in success.cookies

    assert failure.status_code == 401
    assert failure.json()["detail"] == "otp_failed"

    assert {success.status_code, failure.status_code} == {200, 401}
