from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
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
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        if payload.get("type") != "access":
            raise unauthorized
        return UUID(payload["sub"])
    except (JWTError, KeyError, TypeError, ValueError) as error:
        raise unauthorized from error


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


def get_product_client(request: Request) -> ProductClient:
    return request.app.state.product_client


UserId = Annotated[UUID, Depends(get_authenticated_user_id)]
RedisClient = Annotated[Redis, Depends(get_redis)]
Products = Annotated[ProductClient, Depends(get_product_client)]
