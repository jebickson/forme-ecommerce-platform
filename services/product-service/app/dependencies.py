import secrets
import uuid
from typing import Annotated

import httpx
from shop_resilience import ResilientClient
from contextlib import asynccontextmanager
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from jwt import PyJWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.services.catalog import CatalogService
from app.recommendations import RecommendationService

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="http://localhost:8001/auth/login",
)


async def get_catalog_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CatalogService:
    return CatalogService(session, getattr(request.app.state, "recommendation_cache", None))


async def get_recommendation_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RecommendationService:
    return RecommendationService(session, getattr(request.app.state, "recommendation_cache", None))


async def get_current_user_id(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> uuid.UUID:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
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

    await verify_session(token)
    return user_id


CatalogServiceDep = Annotated[CatalogService, Depends(get_catalog_service)]
AuthenticatedUser = Annotated[uuid.UUID, Depends(get_current_user_id)]


async def require_admin(user_id: AuthenticatedUser) -> uuid.UUID:
    allowed_ids = {
        value.strip().lower()
        for value in settings.admin_user_ids.split(",")
        if value.strip()
    }
    if str(user_id).lower() not in allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Product management is restricted to configured admins.",
        )
    return user_id


AdminUser = Annotated[uuid.UUID, Depends(require_admin)]
RecommendationServiceDep = Annotated[RecommendationService, Depends(get_recommendation_service)]
AccessToken = Annotated[str, Depends(oauth2_scheme)]


async def require_internal_service(
    token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    if token is None or not secrets.compare_digest(
        token,
        settings.order_to_product_token or settings.internal_service_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid internal service token is required.",
        )


InternalService = Annotated[None, Depends(require_internal_service)]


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
