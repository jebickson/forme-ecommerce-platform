import asyncio
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlencode

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select, update

from app.dependencies import AdminUser, DBSession, RedisClient
from app.models import AdminMFA, AuthSession, SecurityEvent, User
from app.routers.security import count_attempt
from app.services.auth import verify_password
from app.services.mfa import encrypt_secret, issue_recovery_codes, new_secret, verify_code

router = APIRouter(prefix="/admin/security/mfa", tags=["Security administration"])


class PasswordRequest(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=72)


class CodeRequest(BaseModel):
    code: SecretStr = Field(min_length=6, max_length=20)


class DisableRequest(PasswordRequest, CodeRequest):
    pass


async def _lock_operation(request: Request, db: DBSession, redis: RedisClient, admin: AdminUser):
    session_id = request.state.auth_session_id
    if session_id is None:
        raise HTTPException(401, "Sign in again before changing two-factor authentication.")
    if await count_attempt(redis, "admin-mfa", str(admin.id), 900) > 10:
        raise HTTPException(429, "Too many security requests. Try again later.", headers={"Retry-After": "900"})
    user = await db.scalar(select(User).where(User.id == admin.id).with_for_update().execution_options(populate_existing=True))
    session = await db.scalar(select(AuthSession).where(AuthSession.id == session_id).with_for_update().execution_options(populate_existing=True))
    if (user is None or not user.is_active or session is None or session.revoked_at is not None
            or session.expires_at <= datetime.now(UTC) or session.session_version != user.session_version):
        raise HTTPException(401, "Sign in again before changing two-factor authentication.")
    record = await db.scalar(select(AdminMFA).where(AdminMFA.user_id == admin.id).with_for_update())
    return user, session, record


@router.get("")
async def mfa_status(response: Response, admin: AdminUser, db: DBSession) -> dict:
    response.headers["Cache-Control"] = "no-store"
    record = await db.get(AdminMFA, admin.id)
    return {"enabled": bool(record and record.enabled),
            "recovery_codes_remaining": len(record.recovery_digests) if record and record.enabled else 0}


@router.post("/setup")
async def mfa_setup(payload: PasswordRequest, request: Request, response: Response,
                    admin: AdminUser, db: DBSession, redis: RedisClient) -> dict:
    response.headers["Cache-Control"] = "no-store"
    user, _, record = await _lock_operation(request, db, redis, admin)
    if not await asyncio.to_thread(verify_password, payload.password.get_secret_value(), user.hashed_password):
        raise HTTPException(401, "Invalid password.")
    if record and record.enabled:
        raise HTTPException(409, "Two-factor authentication is already enabled.")
    if record is None:
        record = AdminMFA(user_id=user.id)
        db.add(record)
    secret = new_secret()
    record.encrypted_secret = encrypt_secret(secret)
    record.pending_expires_at = datetime.now(UTC) + timedelta(minutes=10)
    record.last_totp_step = None
    record.recovery_digests = []
    label = quote(f"JebicksonShop:{user.email}", safe="")
    parameters = urlencode({"secret": secret, "issuer": "JebicksonShop", "algorithm": "SHA1", "digits": 6, "period": 30})
    await db.flush()
    return {"secret": secret, "provisioning_uri": f"otpauth://totp/{label}?{parameters}"}


@router.post("/confirm")
async def mfa_confirm(payload: CodeRequest, request: Request, response: Response,
                      admin: AdminUser, db: DBSession, redis: RedisClient) -> dict:
    response.headers["Cache-Control"] = "no-store"
    user, session, record = await _lock_operation(request, db, redis, admin)
    now = datetime.now(UTC)
    if (record is None or record.enabled or record.pending_expires_at is None or record.pending_expires_at <= now
            or not verify_code(record, payload.code.get_secret_value(), allow_recovery=False)):
        raise HTTPException(400, "Invalid code or expired setup.")
    codes = issue_recovery_codes(record)
    record.enabled = True
    record.pending_expires_at = None
    session.mfa_verified = True
    await db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != session.id,
                    AuthSession.revoked_at.is_(None)).values(revoked_at=now))
    db.add(SecurityEvent(kind="admin_mfa_enabled", user_id=user.id))
    await db.flush()
    return {"recovery_codes": codes}


@router.delete("", status_code=204)
async def mfa_disable(payload: DisableRequest, request: Request, admin: AdminUser,
                      db: DBSession, redis: RedisClient) -> None:
    user, _, record = await _lock_operation(request, db, redis, admin)
    password_valid = await asyncio.to_thread(verify_password, payload.password.get_secret_value(), user.hashed_password)
    if not password_valid or record is None or not record.enabled or not verify_code(record, payload.code.get_secret_value()):
        raise HTTPException(401, "Invalid password or authenticator code.")
    record.enabled = False
    record.encrypted_secret = ""
    record.recovery_digests = []
    record.last_totp_step = None
    db.add(SecurityEvent(kind="admin_mfa_disabled", user_id=user.id))
    await db.flush()
