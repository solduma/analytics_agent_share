"""Unit tests for packages/api/src/analytics_agent_api/auth/ldap_client.py."""

import json

from analytics_agent_api.auth.ldap_client import LDAPClient, ldap_client_from_env, ldap_client_from_users_json

_USERS_JSON = json.dumps(
    {
        "alice": {"name": "Alice", "password": "pass", "department_id": "eng", "role": "user"},
    }
)


def test_ldap_client_importable():
    """3.2: LDAPClient and ldap_client_from_env are importable and instantiable."""
    client = ldap_client_from_env()
    assert isinstance(client, LDAPClient)
    assert hasattr(client, "authenticate")


def test_authenticate_returns_none_on_bind_failure():
    """3.3: authenticate returns None when bind fails (wrong password)."""
    client = ldap_client_from_users_json(_USERS_JSON)
    result = client.authenticate("alice", "wrongpassword")
    assert result is None


def test_mock_strategy_accepts_valid_user():
    """3.6: mock strategy accepts valid user from AUTH_USERS_JSON and returns user dict."""
    client = ldap_client_from_users_json(_USERS_JSON)
    result = client.authenticate("alice", "pass")
    assert result is not None
    assert result["user_id"] == "alice"
    assert result["name"] == "Alice"
    assert result["department_id"] == "eng"
    assert "user" in result["roles"]


def test_mock_strategy_returns_none_for_unknown_user():
    """3.7: mock strategy returns None for a username not in AUTH_USERS_JSON."""
    client = ldap_client_from_users_json(_USERS_JSON)
    assert client.authenticate("bob", "pass") is None


def test_mock_strategy_returns_none_for_wrong_password():
    """3.8: mock strategy returns None when password does not match."""
    client = ldap_client_from_users_json(_USERS_JSON)
    assert client.authenticate("alice", "wrong") is None


def test_ldap_route_unreachable_server_does_not_return_501():
    """3.10: POST /auth/ldap with no LDAP server reachable returns 401 or 500, never 501."""
    from analytics_agent_api.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/auth/ldap", json={"id": "alice", "password": "pass"})
    assert response.status_code != 501
