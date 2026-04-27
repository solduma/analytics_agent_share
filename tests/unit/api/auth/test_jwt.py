"""Unit tests for packages/api/src/analytics_agent_api/auth/jwt.py."""

from unittest.mock import patch

import jwt as _jwt
from analytics_agent_api.auth.jwt import (
    decode_pre_auth_jwt,
    issue_pre_auth_jwt,
    issue_session_jwt,
)


def _decode_payload(token: str) -> dict:
    """Decode JWT payload without verifying signature (for inspection in tests)."""
    return _jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])


def test_pre_auth_round_trip():
    """1.1: issue_pre_auth_jwt / decode_pre_auth_jwt round-trip with valid payload."""
    user_data = {"user_id": "u1", "username": "alice", "name": "Alice", "department_id": "eng"}
    token = issue_pre_auth_jwt(user_data)
    result = decode_pre_auth_jwt(token)
    assert result == user_data


def test_pre_auth_rejects_expired():
    """1.2: pre-auth token is rejected once its expiry has passed."""
    past = 1_000_000_000
    with patch("analytics_agent_api.auth.jwt.time.time", return_value=past):
        token = issue_pre_auth_jwt({"user_id": "u1"})
    assert decode_pre_auth_jwt(token) is None


def test_pre_auth_rejects_wrong_sub():
    """1.3: decode_pre_auth_jwt rejects a session token (sub != 'pre_auth')."""
    session_token, *_ = issue_session_jwt({"user_id": "u1"})
    assert decode_pre_auth_jwt(session_token) is None


def test_pre_auth_rejects_tampered_signature():
    """1.4: decode_pre_auth_jwt rejects a token whose signature has been tampered."""
    token = issue_pre_auth_jwt({"user_id": "u1"})
    header, body, sig = token.split(".")
    tampered = f"{header}.{body}.{'A' * len(sig)}"
    assert decode_pre_auth_jwt(tampered) is None


def test_session_issue_returns_token_ttl_and_jti():
    """1.5: issue_session_jwt returns a (token, ttl_seconds, jti) tuple."""
    user_data = {"user_id": "u1", "username": "alice", "name": "Alice", "department_id": "eng"}
    with patch("analytics_agent_api.auth.jwt.get_api_setting_section", return_value={"jwt_expiry_hours": 2}):
        token, ttl, jti = issue_session_jwt(user_data)
    assert isinstance(token, str) and len(token) > 10
    assert ttl == 2 * 3600
    assert isinstance(jti, str) and len(jti) == 36  # UUID4 format
    payload = _decode_payload(token)
    assert payload["exp"] - payload["iat"] == 2 * 3600
    assert payload["sub"] == "session"
    assert payload["jti"] == jti


def test_session_jti_is_unique_per_issuance():
    """Each call to issue_session_jwt produces a distinct jti."""
    _, _, jti1 = issue_session_jwt({"user_id": "u1"})
    _, _, jti2 = issue_session_jwt({"user_id": "u1"})
    assert jti1 != jti2


def test_pre_auth_jti_stripped_from_returned_user_data():
    """decode_pre_auth_jwt must not expose the jti in the returned user_data dict."""
    user_data = {"user_id": "u1", "username": "alice"}
    token = issue_pre_auth_jwt(user_data)
    result = decode_pre_auth_jwt(token)
    assert "jti" not in result
    assert result == user_data


def test_pre_auth_rejects_token_signed_with_different_secret():
    """1.7: pre-auth tokens signed with a different secret are rejected."""
    with patch.dict("os.environ", {"CHAINLIT_AUTH_SECRET": "secret-A"}):
        pre_auth_token = issue_pre_auth_jwt({"user_id": "u1"})

    with patch.dict("os.environ", {"CHAINLIT_AUTH_SECRET": "secret-B"}):
        assert decode_pre_auth_jwt(pre_auth_token) is None
