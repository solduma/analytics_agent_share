"""Unit tests for service_key.py — service API key validation."""

import os
from unittest.mock import patch

import pytest
from analytics_agent_api.auth.service_key import validate_service_key, verify_service_api_key


def test_validate_raises_in_production_with_missing_key():
    """validate_service_key raises RuntimeError when HISTORY_API_KEY is missing in production."""
    with patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
        os.environ.pop("HISTORY_API_KEY", None)
        with pytest.raises(RuntimeError, match="HISTORY_API_KEY"):
            validate_service_key()


def test_validate_raises_in_production_with_placeholder_key():
    """validate_service_key raises RuntimeError for placeholder keys in production."""
    with (
        patch.dict(os.environ, {"HISTORY_API_KEY": "replace-with-a-random-secret", "APP_ENV": "production"}),
        pytest.raises(RuntimeError, match="HISTORY_API_KEY"),
    ):
        validate_service_key()


def test_validate_warns_in_dev_with_missing_key():
    """validate_service_key does not raise when key is missing in dev mode."""
    with patch.dict(os.environ, {"APP_ENV": "dev"}, clear=False):
        os.environ.pop("HISTORY_API_KEY", None)
        validate_service_key()  # should not raise


def test_validate_warns_in_dev_with_placeholder_key():
    """validate_service_key does not raise for placeholder keys in dev mode."""
    with patch.dict(os.environ, {"HISTORY_API_KEY": "replace-with-a-random-secret", "APP_ENV": "dev"}):
        validate_service_key()  # should not raise


def test_validate_passes_with_secure_key():
    """validate_service_key does not raise when a secure key is set."""
    with patch.dict(os.environ, {"HISTORY_API_KEY": "a-real-random-secret-key", "APP_ENV": "production"}):
        validate_service_key()


def test_verify_service_api_key_matches():
    """verify_service_api_key returns True for matching keys."""
    with patch.dict(os.environ, {"HISTORY_API_KEY": "test-key-123"}):
        assert verify_service_api_key("test-key-123") is True


def test_verify_service_api_key_mismatch():
    """verify_service_api_key returns False for non-matching keys."""
    with patch.dict(os.environ, {"HISTORY_API_KEY": "test-key-123"}):
        assert verify_service_api_key("wrong-key") is False


def test_verify_service_api_key_empty_config():
    """verify_service_api_key returns False when HISTORY_API_KEY is not configured."""
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("HISTORY_API_KEY", None)
        assert verify_service_api_key("any-key") is False
