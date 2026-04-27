"""Service API key validator for internal service-to-service calls.

Used by the history router to authenticate requests from the UI and API services.
The calling service proves its identity with the shared HISTORY_API_KEY,
and optionally identifies the user on whose behalf it is acting via X-User-ID.
"""

import hmac
import logging
import os

from fastapi import Header, HTTPException

_logger = logging.getLogger(__name__)

_INSECURE_KEYS = {"replace-with-a-random-secret"}


def _service_key() -> str:
    return os.getenv("HISTORY_API_KEY", "")


def validate_service_key() -> None:
    """Validate that HISTORY_API_KEY is configured and secure.

    - In production (APP_ENV != "dev"): raises RuntimeError if the key is
      missing or matches a known placeholder.
    - In dev mode: logs a warning if the key is missing or insecure, and
      falls back to a dev-only key.
    """
    key = _service_key()
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    insecure = not key or key in _INSECURE_KEYS
    if insecure:
        if is_dev:
            _logger.warning(
                "HISTORY_API_KEY is not set or uses a placeholder (%r). "
                "This is acceptable in development but MUST be changed for production.",
                key or "(empty)",
            )
        else:
            raise RuntimeError(
                "HISTORY_API_KEY must be set to a secure value in production. "
                "Set the HISTORY_API_KEY environment variable to a random secret string."
            )


def verify_service_api_key(api_key: str) -> bool:
    """Constant-time comparison of the provided key against the configured service key."""
    expected = _service_key()
    if not expected:
        return False
    return hmac.compare_digest(api_key, expected)


async def get_service_user(
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
    x_user_id: str | None = Header(default=None, alias="X-User-ID"),
) -> dict:
    """Validate the service API key and return the calling user's identity.

    Returns a dict with ``user_id`` (from X-User-ID, or empty string if not provided).
    Raises 401 if the service key is missing or invalid.
    """
    if not x_api_key or not verify_service_api_key(x_api_key):
        raise HTTPException(status_code=401, detail="Invalid service API key")
    return {"user_id": x_user_id or ""}
