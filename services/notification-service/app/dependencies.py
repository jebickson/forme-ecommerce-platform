import uuid
from typing import Annotated

import httpx
from shop_resilience import ResilientClient
from contextlib import asynccontextmanager
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import PyJWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> uuid.UUID:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_verification_key,
            algorithms=[settings.algorithm],
        )
        if payload.get("type") != "access":
            raise unauthorized
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise unauthorized
        user_id = uuid.UUID(subject)
    except (PyJWTError, ValueError):
        raise unauthorized from None

    await verify_session(credentials.credentials)
    return user_id


async def require_admin(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
) -> uuid.UUID:
    allowed_ids = {
        value.strip().lower()
        for value in settings.admin_user_ids.split(",")
        if value.strip()
    }
    if str(user_id).lower() not in allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This operation is restricted to configured administrators.",
        )
    return user_id


UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
AdminUserId = Annotated[uuid.UUID, Depends(require_admin)]
Database = Annotated[AsyncSession, Depends(get_db)]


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


async def verify_session(token: str) -> None:
    try:
        async with _session_connection() as client:
            response = await client.get(
                settings.user_service_url.rstrip("/") + "/auth/session",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as error:
        raise HTTPException(status_code=503, detail="Session verification is temporarily unavailable.") from error
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")
    if response.status_code != 204:
        raise HTTPException(status_code=503, detail="Session verification is temporarily unavailable.")
