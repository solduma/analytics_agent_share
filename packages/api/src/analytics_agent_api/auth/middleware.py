"""FastAPI auth dependency: validate session token via Redis session store."""

from fastapi import Cookie, Header, HTTPException

from analytics_agent_api.auth.session import read_session


async def get_current_user(
    auth_token: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
) -> dict:
    """Return session claims or raise 401/503.

    Accepts an auth_token cookie (browser requests) or an Authorization: Bearer
    header (server-to-server calls from the Chainlit UI via httpx).
    Returns 503 if the Redis session store is unreachable.
    """
    token = auth_token
    if token is None and authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    claims = await read_session(token)
    if claims is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return claims
