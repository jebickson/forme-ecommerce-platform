from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import PyJWTError
from redis.asyncio import Redis

from app.config import settings
from app.products import ProductClient

bearer_scheme = HTTPBearer(auto_error=False)


async def get_authenticated_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> UUID:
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
        user_id = UUID(payload["sub"])
    except (PyJWTError, KeyError, TypeError, ValueError) as error:
        raise unauthorized from error

    await verify_session(credentials.credentials)
    return user_id


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


def get_product_client(request: Request) -> ProductClient:
    return request.app.state.product_client


UserId = Annotated[UUID, Depends(get_authenticated_user_id)]
RedisClient = Annotated[Redis, Depends(get_redis)]
Products = Annotated[ProductClient, Depends(get_product_client)]


async def verify_session(token: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=3) as client:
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
