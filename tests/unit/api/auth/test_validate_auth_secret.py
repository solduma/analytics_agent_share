"""Unit tests for validate_auth_secret in jwt.py."""

import os
from unittest.mock import patch

import pytest
from analytics_agent_api.auth.jwt import validate_auth_secret


def test_validate_raises_in_production_with_default_secret():
    """validate_auth_secret raises RuntimeError when CHAINLIT_AUTH_SECRET is the default in production."""
    with (
        patch.dict(os.environ, {"CHAINLIT_AUTH_SECRET": "dev-secret-change-me", "APP_ENV": "production"}),
        pytest.raises(RuntimeError, match="CHAINLIT_AUTH_SECRET"),
    ):
        validate_auth_secret()


def test_validate_raises_in_production_with_empty_secret():
    """validate_auth_secret raises RuntimeError when CHAINLIT_AUTH_SECRET is empty in production."""
    env = {"APP_ENV": "production"}
    with patch.dict(os.environ, env, clear=False):
        os.environ.pop("CHAINLIT_AUTH_SECRET", None)
        with pytest.raises(RuntimeError, match="CHAINLIT_AUTH_SECRET"):
            validate_auth_secret()


def test_validate_raises_in_production_with_placeholder_secret():
    """validate_auth_secret raises RuntimeError for known placeholder secrets in production."""
    for placeholder in ("replace-with-chainlit-auth-secret", "replace-with-strong-random-secret"):
        with (
            patch.dict(os.environ, {"CHAINLIT_AUTH_SECRET": placeholder, "APP_ENV": "production"}),
            pytest.raises(RuntimeError, match="CHAINLIT_AUTH_SECRET"),
        ):
            validate_auth_secret()


def test_validate_warns_in_dev_with_default_secret():
    """validate_auth_secret logs a warning but does not raise when secret is default in dev mode."""
    with patch.dict(os.environ, {"CHAINLIT_AUTH_SECRET": "dev-secret-change-me", "APP_ENV": "dev"}):
        validate_auth_secret()  # should not raise


def test_validate_warns_in_dev_with_empty_secret():
    """validate_auth_secret does not raise when secret is empty in dev mode."""
    env = {"APP_ENV": "dev"}
    with patch.dict(os.environ, env, clear=False):
        os.environ.pop("CHAINLIT_AUTH_SECRET", None)
        validate_auth_secret()  # should not raise


def test_validate_passes_with_secure_secret():
    """validate_auth_secret does not raise when CHAINLIT_AUTH_SECRET is a secure value."""
    with patch.dict(os.environ, {"CHAINLIT_AUTH_SECRET": "a-real-secret-not-a-placeholder", "APP_ENV": "production"}):
        validate_auth_secret()
