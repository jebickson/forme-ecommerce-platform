import asyncio
import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import func, select, update

from app.config import settings
from app.dependencies import DBSession, RedisClient
from app.models import AuthSession, PasswordReset, SecurityEvent, User, UserOutboxEvent
from app.schemas import validate_password_strength
from app.services.auth import hash_password

router = APIRouter(tags=["Password recovery"])

RESET_TTL = timedelta(minutes=15)
GENERIC_MESSAGE = "If an active account matches that email, a password reset link will be sent."
INVALID_LINK = "This password reset link is invalid or has expired. Request a new link."
PASSWORD_RULES = "Use 8 to 64 characters, including an uppercase letter and a number. Use a shorter password if it contains many multi-byte characters."
REQUEST_MIN_SECONDS = 0.2

RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""


class ResetRequest(BaseModel):
    email: EmailStr = Field(max_length=255)


class ResetConfirmation(BaseModel):
    token: str = Field(pattern=r"^[a-f0-9]{64}$")
    password: str = Field(min_length=8, max_length=64)
    confirm_password: str = Field(min_length=8, max_length=64)


def _token(reset_id: uuid.UUID) -> str:
    secret = settings.password_reset_signing_key.get_secret_value()
    return hmac.new(secret.encode(), b"password-reset:v1:" + reset_id.bytes, hashlib.sha256).hexdigest()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _enabled() -> bool:
    return (len(settings.password_reset_signing_key.get_secret_value()) >= 32
            and len(settings.password_reset_mail_token.get_secret_value()) >= 32)


async def _within_limit(redis: RedisClient, namespace: str, value: str, limit: int) -> bool:
    # Use a keyed digest so email addresses and IPs never appear in Redis key names.
    key_digest = hmac.new(
        settings.password_reset_signing_key.get_secret_value().encode(),
        value.encode(), hashlib.sha256,
    ).hexdigest()
    try:
        count = await redis.eval(RATE_LIMIT_SCRIPT, 1, f"auth:reset:{namespace}:{key_digest}", 900)
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Password recovery is temporarily unavailable.") from error
    return int(count) <= limit


def _enqueue(session: DBSession, user_id: uuid.UUID, event_type: str, reset_id: uuid.UUID) -> None:
    event_id = uuid.uuid4()
    session.add(UserOutboxEvent(
        id=event_id, event_type=event_type, event_key=f"{event_type}:{reset_id}",
        payload={
            "event_id": str(event_id), "event_type": event_type,
            "user_id": str(user_id), "reset_id": str(reset_id),
        },
    ))


@router.post("/auth/password-reset/request", status_code=202)
async def request_reset(request: Request, session: DBSession, redis: RedisClient):
    start = monotonic()
    try:
        if not _enabled():
            raise HTTPException(status_code=503, detail="Password recovery is temporarily unavailable.")
        ip = request.client.host if request.client else "unknown"
        if not await _within_limit(redis, "request-source", ip, 120):
            return {"message": GENERIC_MESSAGE}
        try:
            data = ResetRequest.model_validate(await request.json())
        except (ValidationError, ValueError):
            return {"message": GENERIC_MESSAGE}
        email = str(data.email).lower()
        if not await _within_limit(redis, "email", email, 5):
            return {"message": GENERIC_MESSAGE}
        # If older data contains multiple case variants, send only for an exact match.
        user = await session.scalar(
            select(User).where(User.email == str(data.email), User.is_active.is_(True))
            .with_for_update()
        )
        if user is None:
            matches = (await session.scalars(
                select(User).where(func.lower(User.email) == email, User.is_active.is_(True))
                .limit(2).with_for_update()
            )).all()
            user = matches[0] if len(matches) == 1 else None
        if user is not None:
            now = datetime.now(UTC)
            reset_id = uuid.uuid4()
            await session.execute(
                update(PasswordReset)
                .where(PasswordReset.user_id == user.id, PasswordReset.invalidated_at.is_(None))
                .values(invalidated_at=now)
            )
            session.add(PasswordReset(
                id=reset_id, user_id=user.id, token_digest=_digest(_token(reset_id)),
                expires_at=now + RESET_TTL,
            ))
            _enqueue(session, user.id, "account.password_reset_requested.v1", reset_id)
            await session.commit()
        return {"message": GENERIC_MESSAGE}
    finally:
        await asyncio.sleep(max(0, REQUEST_MIN_SECONDS - (monotonic() - start)))


@router.post("/auth/password-reset/confirm")
async def confirm_reset(request: Request, session: DBSession, redis: RedisClient):
    if not _enabled():
        raise HTTPException(status_code=503, detail="Password recovery is temporarily unavailable.")
    ip = request.client.host if request.client else "unknown"
    if not await _within_limit(redis, "confirm-source", ip, 120):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait and try again.")
    try:
        data = ResetConfirmation.model_validate(await request.json())
    except (ValidationError, ValueError):
        raise HTTPException(status_code=400, detail=INVALID_LINK) from None
    if data.password != data.confirm_password:
        raise HTTPException(status_code=422, detail="Passwords do not match.")
    try:
        validate_password_strength(data.password)
    except ValueError:
        raise HTTPException(status_code=422, detail=PASSWORD_RULES) from None
    digest = _digest(data.token)
    if not await _within_limit(redis, "token", digest, 10):
        raise HTTPException(status_code=429, detail="Too many attempts. Please request a new link.")

    user_id = await session.scalar(select(PasswordReset.user_id).where(PasswordReset.token_digest == digest))
    if user_id is None:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    # Take locks in the same order as the request endpoint to serialize resets.
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    reset = await session.scalar(
        select(PasswordReset).where(PasswordReset.token_digest == digest)
        .with_for_update().execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if not user or not user.is_active or not reset or reset.invalidated_at or reset.expires_at <= now:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    user.hashed_password = await asyncio.to_thread(hash_password, data.password)
    user.session_version += 1
    await session.execute(
        update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.add(SecurityEvent(kind="password_reset_completed", user_id=user.id))
    await session.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.invalidated_at.is_(None))
        .values(invalidated_at=now)
    )
    _enqueue(session, user.id, "account.password_changed.v1", reset.id)
    await session.commit()
    return {"message": "Password reset. Sign in with your new password."}


@router.get("/internal/password-resets/{reset_id}/delivery", include_in_schema=False)
async def reset_delivery(
    reset_id: uuid.UUID, session: DBSession, response: Response,
    token: Annotated[str | None, Header(alias="X-Password-Reset-Mail-Token")] = None,
):
    expected = settings.password_reset_mail_token.get_secret_value()
    if not _enabled() or not token or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Service authentication required.")
    record = (await session.execute(
        select(PasswordReset, User).join(User, User.id == PasswordReset.user_id)
        .where(
            PasswordReset.id == reset_id, User.is_active.is_(True),
            PasswordReset.invalidated_at.is_(None), PasswordReset.expires_at > datetime.now(UTC),
        )
    )).one_or_none()
    if record is None:
        raise HTTPException(status_code=404, detail="Reset request is no longer active.")
    reset, user = record
    reset_token = _token(reset.id)
    if not hmac.compare_digest(_digest(reset_token), reset.token_digest):
        raise HTTPException(status_code=404, detail="Reset request is no longer active.")
    response.headers["Cache-Control"] = "no-store"
    return {"email": user.email, "first_name": user.first_name, "token": reset_token}
