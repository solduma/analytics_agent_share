"""JWT utilities for login flow.

Two token types:
- pre_auth  short-lived (configurable), issued after LDAP passes, consumed by /auth/otp
- session   long-lived  (configurable hours), issued after OTP passes

Session validity is enforced by the Redis session store (analytics_agent_api.auth.session),
not by JWT decode — so this module has no Redis dependency.
"""

import logging
import os
import time
import uuid

import jwt as _jwt
from dotenv import load_dotenv

from analytics_agent_api.settings import get_api_setting_section

load_dotenv()

_PRE_AUTH_TTL_FALLBACK = 5 * 60

_INSECURE_SECRETS = {"dev-secret-change-me", "replace-with-chainlit-auth-secret", "replace-with-strong-random-secret"}

_logger = logging.getLogger(__name__)

__all__ = [
    "decode_pre_auth_jwt",
    "issue_pre_auth_jwt",
    "issue_session_jwt",
    "validate_auth_secret",
]


def _secret() -> bytes:
    return os.getenv("CHAINLIT_AUTH_SECRET", "dev-secret-change-me").encode()


def validate_auth_secret() -> None:
    """Validate that CHAINLIT_AUTH_SECRET is secure.

    - In production (APP_ENV != "dev"): raises RuntimeError if the secret is
      missing or matches a known insecure default.
    - In dev mode: logs a warning if the secret is missing or insecure.
    """
    secret = os.getenv("CHAINLIT_AUTH_SECRET", "")
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    insecure = not secret or secret in _INSECURE_SECRETS
    if insecure:
        if is_dev:
            _logger.warning(
                "CHAINLIT_AUTH_SECRET is not set or uses an insecure default (%r). "
                "This is acceptable in development but MUST be changed for production.",
                secret or "(empty)",
            )
        else:
            raise RuntimeError(
                "CHAINLIT_AUTH_SECRET must be set to a secure value in production. "
                "Set the CHAINLIT_AUTH_SECRET environment variable to a random secret string."
            )


def _issue(payload: dict, ttl_seconds: int) -> str:
    now = int(time.time())
    full = {**payload, "iat": now, "exp": now + ttl_seconds}
    return _jwt.encode(full, _secret(), algorithm="HS256")


def _decode(token: str) -> dict | None:
    """Return payload dict if signature and expiry are valid, else None."""
    try:
        return _jwt.decode(token, _secret(), algorithms=["HS256"])
    except _jwt.ExpiredSignatureError:
        return None
    except _jwt.InvalidTokenError:
        return None


def _pre_auth_ttl() -> int:
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    key = "qa_pre_auth_ttl_seconds" if is_dev else "pre_auth_ttl_seconds"
    auth_section = get_api_setting_section("auth")
    value = auth_section.get(key)
    if isinstance(value, int) and value > 0:
        return value
    return _PRE_AUTH_TTL_FALLBACK


def issue_pre_auth_jwt(user_data: dict) -> str:
    """Issue a short-lived token after LDAP succeeds, before OTP is verified."""
    return _issue({"sub": "pre_auth", "jti": str(uuid.uuid4()), **user_data}, _pre_auth_ttl())


def decode_pre_auth_jwt(token: str) -> dict | None:
    """Return user_data dict if token is valid pre-auth JWT, else None."""
    payload = _decode(token)
    if payload and payload.get("sub") == "pre_auth":
        return {k: v for k, v in payload.items() if k not in ("sub", "iat", "exp", "jti")}
    return None


def issue_session_jwt(user_data: dict) -> tuple[str, int, str]:
    """Issue the long-lived session JWT after OTP succeeds.

    Returns (token, ttl_seconds, jti) so the caller can write the session to Redis
    with the same TTL and include the jti in stored claims for per-token revocation.
    """
    auth_cfg = get_api_setting_section("auth")
    expiry_hours = int(auth_cfg.get("jwt_expiry_hours", 8))
    ttl = expiry_hours * 3600
    jti = str(uuid.uuid4())
    return _issue({"sub": "session", "jti": jti, **user_data}, ttl), ttl, jti
