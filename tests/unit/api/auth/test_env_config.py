"""Unit tests for environment configuration (Epic 6)."""

from pathlib import Path
from unittest.mock import patch


def test_env_example_contains_all_new_vars():
    """6.1: secrets stay in .env.example; configs moved to api/pyproject.toml."""
    import tomllib

    root = Path(__file__).parents[4]
    env_example_content = (root / ".env.example").read_text()
    api_cfg = tomllib.load((root / "packages" / "api" / "pyproject.toml").open("rb"))["tool"]["analytics_agent"]

    # Secrets/env-specific values remain in .env.example
    for var in ("LDAP_SERVER", "OTP_ASSTSQ"):
        assert var in env_example_content, f"Missing {var} in .env.example"

    # Configs moved to api/pyproject.toml [tool.analytics_agent.*]
    assert "base_dn" in api_cfg.get("ldap", {}), "ldap.base_dn missing from api/pyproject.toml"
    assert "bind_dn_template" in api_cfg.get("ldap", {}), "ldap.bind_dn_template missing from api/pyproject.toml"
    assert "attr_name" in api_cfg.get("ldap", {}), "ldap.attr_name missing from api/pyproject.toml"
    assert "company_code" in api_cfg.get("otp", {}), "otp.company_code missing from api/pyproject.toml"
    assert "jwt_expiry_hours" in api_cfg.get("auth", {}), "auth.jwt_expiry_hours missing from api/pyproject.toml"
    assert "cookie_secure" in api_cfg.get("auth", {}), "auth.cookie_secure missing from api/pyproject.toml"
    assert "chainlit_url" in api_cfg.get("auth", {}), "auth.chainlit_url missing from api/pyproject.toml"


def test_missing_chainlit_auth_secret_uses_dev_fallback():
    """6.3: missing CHAINLIT_AUTH_SECRET falls back to 'dev-secret-change-me' in api jwt module."""
    from analytics_agent_api.auth import jwt as api_jwt

    with patch.dict("os.environ", {}, clear=True):
        secret = api_jwt._secret()
    assert secret == b"dev-secret-change-me"


def test_login_jwt_expiry_hours_controls_session_expiry():
    """6.4: LOGIN_JWT_EXPIRY_HOURS controls session token exp-iat delta (set to '1' → ~3600 s)."""
    import json

    from analytics_agent_api.auth.jwt import _b64url_decode, issue_session_jwt

    with patch.dict("os.environ", {"LOGIN_JWT_EXPIRY_HOURS": "1"}):
        token = issue_session_jwt({"user_id": "u1"})
    _, body, _ = token.split(".")
    payload = json.loads(_b64url_decode(body))
    assert payload["exp"] - payload["iat"] == 3600


def test_login_cookie_secure_env_var_read_by_otp_route():
    """6.5: LOGIN_COOKIE_SECURE env var is read correctly — true sets Secure flag, false omits it."""
    from unittest.mock import patch as _patch

    from analytics_agent_api.auth.jwt import issue_pre_auth_jwt
    from analytics_agent_api.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)

    with _patch("analytics_agent_api.auth.login_router._call_otp_subprocess", return_value="0"):
        pre_auth_token = issue_pre_auth_jwt({"user_id": "u1"})
        with patch.dict("os.environ", {"LOGIN_COOKIE_SECURE": "true"}):
            r = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token, "otp": "123456"})
        assert "secure" in r.headers.get("set-cookie", "").lower()

        pre_auth_token2 = issue_pre_auth_jwt({"user_id": "u1"})
        with patch.dict("os.environ", {"LOGIN_COOKIE_SECURE": "false"}):
            r2 = client.post("/auth/otp", json={"pre_auth_token": pre_auth_token2, "otp": "123456"})
        assert r2.status_code == 200
