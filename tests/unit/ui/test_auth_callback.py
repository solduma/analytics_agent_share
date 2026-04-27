"""Unit tests for UI auth_callback (header auth hook)."""

from unittest.mock import AsyncMock, patch

import pytest
from analytics_agent_ui.app import auth_callback

USER_CLAIMS = {
    "user_id": "u1",
    "username": "alice",
    "name": "Alice",
    "department_id": "dept-1",
    "roles": ["admin", "user"],
}


def _mock_verify(claims: dict | None):
    """Patch _verify_session_token to return `claims` without hitting the API."""
    return patch("analytics_agent_ui.app._verify_session_token", new=AsyncMock(return_value=claims))


@pytest.mark.asyncio
async def test_header_auth_callback_returns_user_for_valid_session_cookie():
    """5.8: header auth callback returns cl.User for a valid session JWT cookie."""
    with _mock_verify(USER_CLAIMS):
        user = await auth_callback({"cookie": "theme=dark; auth_token=tok123; csrftoken=abc"})

    assert user is not None
    assert user.identifier == "u1"
    assert user.metadata == {
        "roles": ["admin", "user"],
        "username": "alice",
        "name": "Alice",
        "department_id": "dept-1",
    }


@pytest.mark.asyncio
async def test_header_auth_callback_returns_none_when_cookie_is_absent():
    """5.9: header auth callback returns None when auth_token cookie is absent."""
    assert await auth_callback({}) is None
    assert await auth_callback({"cookie": "theme=dark; csrftoken=abc"}) is None


@pytest.mark.asyncio
async def test_header_auth_callback_returns_none_for_invalid_token():
    """5.9: header auth callback returns None when API rejects the token."""
    with _mock_verify(None):
        user = await auth_callback({"cookie": "auth_token=bad-token"})

    assert user is None


@pytest.mark.asyncio
async def test_header_auth_callback_returns_none_when_user_id_missing():
    """5.10: header auth callback returns None when claims carry no user_id."""
    with _mock_verify({"username": "alice"}):
        user = await auth_callback({"cookie": "auth_token=tok123"})

    assert user is None
