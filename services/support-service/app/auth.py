from typing import Annotated
from uuid import UUID
import httpx
from shop_resilience import ResilientClient
from contextlib import asynccontextmanager
from fastapi import Depends, HTTPException, WebSocket
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import PyJWTError
from app.config import settings

bearer = HTTPBearer(auto_error=False)

def allowed_ids(value: str) -> set[str]: return {part.strip().lower() for part in value.split(",") if part.strip()}

def _decode(token: str) -> UUID:
    try:
        payload = jwt.decode(
            token, settings.jwt_verification_key, algorithms=[settings.algorithm],
            options={"require": ["exp", "sub"]},
        )
        if payload.get("type") != "access": raise ValueError
        return UUID(payload["sub"])
    except (PyJWTError, ValueError, KeyError, TypeError):
        raise HTTPException(401, "A valid access token is required.", headers={"WWW-Authenticate": "Bearer"}) from None

_session_http: httpx.AsyncClient | None = None


@asynccontextmanager
async def session_http_pool():
    global _session_http
    async with ResilientClient(
        dependency="user-service",
        timeout=httpx.Timeout(3, connect=1, pool=0.75),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    ) as client:
        _session_http = client
        try:
            yield
        finally:
            _session_http = None


@asynccontextmanager
async def _session_connection():
    if _session_http is not None:
        yield _session_http
    else:
        async with ResilientClient(dependency="user-service", timeout=3) as client:
            yield client


async def verify_token(token: str) -> UUID:
    user_id = _decode(token)
    try:
        async with _session_connection() as client:
            response = await client.get(f"{settings.user_service_url.rstrip('/')}/auth/session", headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Session verification is temporarily unavailable.") from exc
    if response.status_code in (401, 403): raise HTTPException(401, "Your session has expired. Sign in again.")
    if response.status_code != 204: raise HTTPException(503, "Session verification is temporarily unavailable.")
    return user_id

async def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> UUID:
    token = credentials.credentials if credentials else None
    if not token: raise HTTPException(401, "A valid access token is required.")
    return await verify_token(token)

async def websocket_user(ws: WebSocket) -> UUID:
    origin = ws.headers.get("origin", "")
    if origin not in {o.strip() for o in settings.allowed_origins.split(",") if o.strip()}:
        raise HTTPException(403, "WebSocket origin is not allowed.")
    token = ws.cookies.get("store_access")
    if not token: raise HTTPException(401, "Sign in to use support chat.")
    return await verify_token(token)

async def admin_user(user_id: Annotated[UUID, Depends(current_user)]) -> UUID:
    if str(user_id).lower() not in allowed_ids(settings.admin_user_ids) | allowed_ids(settings.support_agent_user_ids):
        raise HTTPException(403, "This operation is restricted to support administrators.")
    return user_id

UserId = Annotated[UUID, Depends(current_user)]
AgentId = Annotated[UUID, Depends(admin_user)]
