from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config import settings

bearer_scheme = HTTPBearer(auto_error=False)


async def get_access_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    if credentials is None:
        raise _unauthorized()
    return credentials.credentials


async def get_current_user_id(
    token: Annotated[str, Depends(get_access_token)],
) -> UUID:
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        if payload.get("type") != "access":
            raise _unauthorized()
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise _unauthorized()
        return UUID(subject)
    except (JWTError, ValueError):
        raise _unauthorized() from None


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


UserId = Annotated[UUID, Depends(get_current_user_id)]
AccessToken = Annotated[str, Depends(get_access_token)]
