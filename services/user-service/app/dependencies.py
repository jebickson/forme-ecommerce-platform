import uuid
from datetime import UTC, datetime
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from jwt import PyJWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import AdminMFA, AuthSession, User
from app.repositories.user import UserRepository
from app.services.user import UserService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_redis() -> aioredis.Redis:
    client = aioredis.Redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )
    try:
        yield client
    finally:
        await client.aclose()


async def get_user_repository(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> UserRepository:
    return UserRepository(session)


async def get_current_user(
    request: Request,
    token: Annotated[str, Depends(oauth2_scheme)],
    repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.jwt_verification_key,
            algorithms=[settings.algorithm],
            options={"require": ["exp", "sub"]},
        )
        subject = payload.get("sub")
        if payload.get("type") != "access" or not isinstance(subject, str):
            raise credentials_exception
        user_id = uuid.UUID(subject)
        session_value = payload.get("sid")
        if "sid" in payload and not isinstance(session_value, str):
            raise credentials_exception
        session_id = uuid.UUID(session_value) if session_value else None
        if "sid" in payload and session_id is None:
            raise credentials_exception
    except (PyJWTError, ValueError) as error:
        raise credentials_exception from error

    user = await repo.get_by_id(user_id)
    version = payload.get("sv", 0)
    if user is None or type(version) is not int or version != user.session_version:
        raise credentials_exception
    session = None
    if session_id is not None:
        session = await repo.session.get(AuthSession, session_id)
        if (session is None or session.user_id != user_id or session.revoked_at is not None
                or session.expires_at <= datetime.now(UTC) or session.session_version != version):
            raise credentials_exception
    if is_admin_id(user_id) and (session is None or not session.mfa_verified):
        mfa = await repo.session.get(AdminMFA, user_id)
        if mfa is not None and mfa.enabled:
            raise credentials_exception
    request.state.auth_session_id = session_id
    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )
    return current_user


def is_admin_id(user_id: uuid.UUID) -> bool:
    return str(user_id) in {value.strip().lower() for value in settings.admin_user_ids.split(",")}


async def require_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    if not is_admin_id(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This operation is restricted to configured administrators.",
        )
    return current_user

async def get_user_service(
    repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> UserService:
    return UserService(repo)


# Type aliases for cleaner endpoint signatures
DBSession = Annotated[AsyncSession, Depends(get_db)]
RedisClient = Annotated[aioredis.Redis, Depends(get_redis)]
UserRepo = Annotated[UserRepository, Depends(get_user_repository)]
CurrentUser = Annotated[User, Depends(get_current_active_user)]
AdminUser = Annotated[User, Depends(require_admin)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
