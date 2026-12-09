from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.config import settings
from app.dependencies import CurrentUser, DBSession, RedisClient, UserServiceDep, is_admin_id
from app.models import AdminMFA, AuthSession, SecurityEvent, User
from app.routers.security import count_attempt
from app.routers.session import session_tokens
from app.schemas import TokenResponse, UserRegister, UserResponse
from app.services.mfa import verify_code

router = APIRouter(prefix="/auth", tags=["Authentication"])
LOGIN_WINDOW_SECONDS = 900


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(data: UserRegister, service: UserServiceDep) -> UserResponse:
    user = await service.register(data)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def login(
    request: Request,
    response: Response,
    service: UserServiceDep,
    db: DBSession,
    redis: RedisClient,
    form_data: OAuth2PasswordRequestForm = Depends(),
    otp: str | None = Form(default=None, max_length=20),
) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    source = request.client.host if request.client else "unknown"
    limits = [("login-source", source, 500)]
    if len(form_data.username) <= 255:
        identifier = form_data.username.casefold()
        limits.extend((("login-account", identifier, 40), ("login-device", f"{source}:{identifier}", 10)))
    device_count = 0
    for bucket, identifier, limit in limits:
        count = await count_attempt(redis, bucket, identifier, LOGIN_WINDOW_SECONDS)
        if bucket == "login-device":
            device_count = count
        if count > limit:
            if count == limit + 1:
                db.add(SecurityEvent(kind="login_rate_limited"))
                await db.commit()
            raise HTTPException(429, "Too many sign-in attempts. Try again later.",
                                headers={"Retry-After": str(LOGIN_WINDOW_SECONDS), "Cache-Control": "no-store"})
    if len(form_data.username) > 255:
        raise HTTPException(401, "Invalid email or password")
    try:
        user = await service.authenticate(form_data.username, form_data.password)
    except HTTPException as error:
        if error.status_code == 401 and device_count == 5:
            db.add(SecurityEvent(kind="login_attempts_suspicious"))
            await db.commit()
        raise
    version = user.session_version
    # Serialize the credential check result with password resets before granting a session.
    user = await db.scalar(select(User).where(User.id == user.id).with_for_update()
                           .execution_options(populate_existing=True))
    if user is None or not user.is_active or user.session_version != version:
        raise HTTPException(401, "Invalid email or password")
    admin = is_admin_id(user.id)
    mfa = await db.scalar(select(AdminMFA).where(AdminMFA.user_id == user.id).with_for_update()) if admin else None
    mfa_verified = bool(mfa and mfa.enabled)
    if mfa_verified and (otp is None or not verify_code(mfa, otp)):
        if otp is not None and device_count == 5:
            db.add(SecurityEvent(kind="admin_mfa_attempts_suspicious", user_id=user.id))
            await db.commit()
        raise HTTPException(401, "Authenticator or recovery code required.", headers={"Cache-Control": "no-store"})
    now = datetime.now(UTC)
    session = AuthSession(
        id=uuid4(), user_id=user.id, session_version=version,
        mfa_verified=mfa_verified,
        created_at=now, last_used_at=now, expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    tokens = session_tokens(session)
    event = "admin_login_success" if admin else "login_success"
    db.add_all([session, SecurityEvent(kind=event, user_id=user.id)])
    await db.flush()
    return tokens

@router.get("/session", status_code=status.HTTP_204_NO_CONTENT)
async def check_session(response: Response, _user: CurrentUser) -> None:
    response.headers["Cache-Control"] = "no-store"
    return None
