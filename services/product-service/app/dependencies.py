import secrets
import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.services.catalog import CatalogService

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="http://localhost:8001/auth/login",
)


async def get_catalog_service(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CatalogService:
    return CatalogService(session)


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
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        if payload.get("type") != "access":
            raise unauthorized
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise unauthorized
        return uuid.UUID(subject)
    except (JWTError, ValueError):
        raise unauthorized from None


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


async def require_internal_service(
    token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    if token is None or not secrets.compare_digest(
        token,
        settings.internal_service_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid internal service token is required.",
        )


InternalService = Annotated[None, Depends(require_internal_service)]
