"""Redis-backed session store for auth_token validation.

Sessions are written on successful login (POST /auth/otp) and deleted on logout
(GET /auth/logout). GET /auth/verify and the request middleware both read from here.

Redis is a hard dependency: if it is unavailable, read_session returns None and
write_session returns False, causing auth to fail closed.
"""

import contextlib
import hashlib
import json

from analytics_agent_api.settings import get_api_setting_section

_CACHE_KEY_PREFIX = "auth_verify:"

_async_redis = None
_async_redis_initialized = False


def session_key(token: str) -> str:
    """Return the Redis key for a session token."""
    return f"{_CACHE_KEY_PREFIX}{hashlib.sha256(token.encode()).hexdigest()}"


async def _get_redis():
    global _async_redis, _async_redis_initialized
    if _async_redis_initialized:
        return _async_redis
    _async_redis_initialized = True
    try:
        import redis.asyncio as aioredis

        redis_cfg = get_api_setting_section("redis")
        port = int(redis_cfg.get("port", 6379))
        url = f"redis://localhost:{port}/0"
        _async_redis = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
    except Exception:
        _async_redis = None
    return _async_redis


async def read_session(token: str) -> dict | None:
    """Return claims dict if the session exists in Redis, else None."""
    r = await _get_redis()
    if r is None:
        return None
    try:
        value = await r.get(session_key(token))
    except Exception:
        return None
    return json.loads(value) if value is not None else None


async def write_session(token: str, claims: dict, ttl_seconds: int) -> bool:
    """Persist session claims to Redis. Returns False if Redis is unavailable."""
    r = await _get_redis()
    if r is None:
        return False
    try:
        await r.setex(session_key(token), ttl_seconds, json.dumps(claims))
        return True
    except Exception:
        return False


async def delete_session(token: str) -> None:
    """Remove session from Redis. Best-effort — no-ops if Redis is unavailable."""
    r = await _get_redis()
    if r is None:
        return
    with contextlib.suppress(Exception):
        await r.delete(session_key(token))
