from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user_id(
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
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise unauthorized
        return UUID(subject)
    except (JWTError, ValueError):
        raise unauthorized from None


async def require_admin(
    user_id: Annotated[UUID, Depends(get_current_user_id)],
) -> UUID:
    allowed_ids = {
        value.strip().lower()
        for value in settings.admin_user_ids.split(",")
        if value.strip()
    }
    if str(user_id).lower() not in allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shipment management is restricted to configured admins.",
        )
    return user_id


UserId = Annotated[UUID, Depends(get_current_user_id)]
AdminUserId = Annotated[UUID, Depends(require_admin)]
Database = Annotated[AsyncSession, Depends(get_db)]
