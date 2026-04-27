"""Login routes: GET /login, POST /auth/ldap, POST /auth/otp, GET /auth/logout, GET /auth/verify."""

import os

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from analytics_agent_api.auth.jwt import (
    decode_pre_auth_jwt,
    issue_pre_auth_jwt,
    issue_session_jwt,
)
from analytics_agent_api.auth.ldap_client import ldap_client_from_config
from analytics_agent_api.auth.session import delete_session, read_session, write_session
from analytics_agent_api.login_assets import LOGIN_HTML_PATH
from analytics_agent_api.settings import get_api_setting_section

router = APIRouter()

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class LDAPAuthRequest(BaseModel):
    """Stage 1: ID + password submitted from the login form."""

    id: str
    password: str


class OTPAuthRequest(BaseModel):
    """Stage 2: OTP code + the pre-auth token issued by /auth/ldap."""

    pre_auth_token: str
    otp: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/auth/verify")
async def verify_token(request: Request) -> dict:
    """Validate a session token and return user claims.

    Accepts Authorization: Bearer <token>. Returns 401 if the token is not
    in the session store (expired, logged out, or never issued).
    Returns 503 if the Redis session store is unreachable.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing_token")
    token = auth_header[7:]
    claims = await read_session(token)
    if claims is None:
        raise HTTPException(status_code=401, detail="invalid_token")
    return claims


@router.get("/auth/config")
async def auth_config() -> dict:
    """Return session timeout settings for the frontend.

    Selects dev or prod idle timeout based on APP_ENV.
    """
    auth_section = get_api_setting_section("auth")
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    timeout_key = "session_idle_timeout_dev_seconds" if is_dev else "session_idle_timeout_seconds"
    idle_timeout = auth_section.get(timeout_key)
    if not isinstance(idle_timeout, int) or idle_timeout <= 0:
        idle_timeout = 40 if is_dev else 600
    warn_before = auth_section.get("session_warn_before_seconds")
    if not isinstance(warn_before, int) or warn_before <= 0:
        warn_before = 30
    return {"idle_timeout_seconds": idle_timeout, "warn_before_seconds": warn_before}


@router.get("/login")
async def login_page() -> FileResponse:
    """Serve the custom login HTML page."""
    return FileResponse(LOGIN_HTML_PATH, media_type="text/html")


@router.post("/auth/ldap")
async def ldap_auth(body: LDAPAuthRequest) -> dict:
    """Stage 1 — validate ID + password against LDAP.

    Returns a short-lived pre_auth_token on success (5-minute TTL).
    The OTP popup should appear immediately after; the token is consumed by /auth/otp.
    """
    client = ldap_client_from_config()
    user_data = client.authenticate(body.id, body.password)
    if user_data is None:
        raise HTTPException(status_code=401, detail="invalid_credentials")
    return {"pre_auth_token": issue_pre_auth_jwt(user_data)}


@router.get("/auth/logout")
async def logout(request: Request) -> RedirectResponse:
    """Delete the session from the store and redirect to the login page.

    Must be a GET navigated to directly (window.location.replace) so that
    the browser includes the httpOnly cookie in the request — cross-origin
    fetch with credentials is blocked by CORS when allow_origins='*'.
    """
    auth_token = request.cookies.get("auth_token")
    if auth_token:
        await delete_session(auth_token)
    auth_cfg = get_api_setting_section("auth")
    secure = bool(auth_cfg.get("cookie_secure", False))
    login_url = auth_cfg.get("base_url", "http://localhost:8000") + "/login"
    resp = RedirectResponse(url=login_url, status_code=302)
    resp.delete_cookie(
        key="auth_token",
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    resp.delete_cookie(
        key="auth_presence",
        path="/",
        httponly=False,
        samesite="lax",
        secure=secure,
    )
    return resp


@router.post("/auth/otp")
async def otp_auth(body: OTPAuthRequest, request: Request, response: Response) -> dict:
    """Stage 2 — validate OTP, write session to Redis, issue session JWT cookie.

    Validates the pre_auth_token, then calls the OTP JAR subprocess.
    On success writes the session to Redis and sets an httpOnly auth_token cookie.
    Returns 503 if the Redis session store is unavailable.
    """
    user_data = decode_pre_auth_jwt(body.pre_auth_token)
    if user_data is None:
        raise HTTPException(status_code=401, detail="session_expired")

    result = _call_otp_subprocess(
        user_id=user_data["user_id"],
        otp=body.otp,
        client_ip=_client_ip(request),
    )

    if result == "6000":
        raise HTTPException(status_code=401, detail="otp_failed")
    if result != "0":
        raise HTTPException(status_code=500, detail="otp_system_error")

    session_jwt, ttl, jti = issue_session_jwt(user_data)
    stored = await write_session(session_jwt, {**user_data, "jti": jti}, ttl)
    if not stored:
        raise HTTPException(status_code=503, detail="session_store_unavailable")

    auth_cfg = get_api_setting_section("auth")
    secure = bool(auth_cfg.get("cookie_secure", False))
    response.set_cookie(
        key="auth_token",
        value=session_jwt,
        httponly=True,
        samesite="lax",
        path="/",
        secure=secure,
    )
    response.set_cookie(
        key="auth_presence",
        value="1",
        httponly=False,
        samesite="lax",
        path="/",
        secure=secure,
    )
    ui_url = get_api_setting_section("auth").get("ui_url", "http://localhost:8001")
    return {"redirect": ui_url}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "127.0.0.1"


def _call_otp_subprocess(user_id: str, otp: str, client_ip: str) -> str:
    """Call the Java OTP CLI JAR and return the result code string.

    Expects stdout of exactly one line: "0" for success, "6000" for failure.
    Any exception or non-zero exit is treated as a system error (returns "error").
    """
    import subprocess

    otp_cfg = get_api_setting_section("otp")
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    env_cfg: dict = otp_cfg.get("dev" if is_dev else "prod", {})
    jar_path = otp_cfg.get("jar_path", "packages/api/lib/otp-cli.jar")
    company_code = env_cfg.get("company_code", "tcapital")
    asstsq = otp_cfg.get("asstsq", "")

    cmd = ["java", "-jar", jar_path, company_code, user_id, otp, asstsq, client_ip]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return result.stdout.strip()
    except Exception:
        return "error"
