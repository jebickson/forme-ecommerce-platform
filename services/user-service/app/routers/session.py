import hashlib
import hmac
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
import jwt
from jwt import PyJWTError
from sqlalchemy import select

from app.config import settings
from app.dependencies import CurrentUser, DBSession, RedisClient, is_admin_id
from app.models import AdminMFA, AuthSession, SecurityEvent, User
from app.routers.security import count_attempt
from app.schemas import RefreshRequest, SessionResponse, TokenResponse
from app.services.auth import create_access_token, create_refresh_token

router = APIRouter(prefix="/auth", tags=["Authentication"])


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _decode(token: str, kind: str) -> tuple[UUID, UUID, int] | None:
    if len(token) > 4096:
        return None
    try:
        claims = jwt.decode(token, settings.jwt_verification_key, algorithms=[settings.algorithm],
                            options={"require": ["exp", "sub"]})
        version = claims.get("sv")
        if claims.get("type") != kind or type(version) is not int:
            return None
        return UUID(claims["sub"]), UUID(claims["sid"]), version
    except (PyJWTError, ValueError, TypeError, AttributeError, KeyError):
        return None


def session_tokens(session: AuthSession) -> TokenResponse:
    refresh = create_refresh_token(str(session.user_id), session.session_version,
                                   session_id=session.id, expires_at=session.expires_at)
    session.refresh_digest = token_digest(refresh)
    return TokenResponse(
        access_token=create_access_token(str(session.user_id), session.session_version, session_id=session.id),
        refresh_token=refresh,
        access_expires_in=settings.access_token_expire_minutes * 60,
        refresh_expires_in=max(0, int((session.expires_at - datetime.now(UTC)).total_seconds())),
    )


def _invalid_refresh() -> HTTPException:
    return HTTPException(401, "Session expired. Sign in again.", headers={"Cache-Control": "no-store"})


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: RefreshRequest, request: Request, response: Response,
                  db: DBSession, redis: RedisClient) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    source = request.client.host if request.client else "unknown"
    if await count_attempt(redis, "refresh-source", source, 60) > 500:
        raise HTTPException(429, "Too many session requests. Try again shortly.", headers={"Retry-After": "60"})
    token = data.refresh_token.get_secret_value()
    claims = _decode(token, "refresh")
    if claims is None:
        raise _invalid_refresh()
    user_id, session_id, version = claims
    user = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    session = await db.scalar(select(AuthSession).where(AuthSession.id == session_id).with_for_update())
    now = datetime.now(UTC)
    if (user is None or not user.is_active or user.session_version != version or session is None
            or session.user_id != user_id or session.session_version != version
            or session.revoked_at is not None or session.expires_at <= now):
        raise _invalid_refresh()
    if is_admin_id(user_id) and not session.mfa_verified:
        mfa = await db.get(AdminMFA, user_id)
        if mfa is not None and mfa.enabled:
            raise _invalid_refresh()
    if not hmac.compare_digest(session.refresh_digest, token_digest(token)):
        # A signed token belonging to this family has been used after rotation.
        session.revoked_at = now
        db.add(SecurityEvent(kind="refresh_token_reused", user_id=user_id))
        await db.commit()
        raise _invalid_refresh()
    session.last_used_at = now
    tokens = session_tokens(session)
    await db.flush()
    return tokens


@router.get("/sessions")
async def list_sessions(request: Request, response: Response, user: CurrentUser, db: DBSession,
                        limit: int = Query(default=30, ge=1, le=100),
                        offset: int = Query(default=0, ge=0, le=10000)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    active = await db.scalars(select(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.session_version == user.session_version,
        AuthSession.revoked_at.is_(None), AuthSession.expires_at > datetime.now(UTC),
    ).order_by(AuthSession.last_used_at.desc(), AuthSession.id.desc()).offset(offset).limit(limit))
    current = request.state.auth_session_id
    return {"items": [SessionResponse(id=s.id, created_at=s.created_at, last_used_at=s.last_used_at,
                                     expires_at=s.expires_at, current=s.id == current) for s in active]}


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: UUID, user: CurrentUser, db: DBSession) -> None:
    session = await db.scalar(select(AuthSession).where(AuthSession.id == session_id,
                                                      AuthSession.user_id == user.id).with_for_update())
    if session is None:
        raise HTTPException(404, "Session not found.")
    if session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.add(SecurityEvent(kind="session_revoked", user_id=user.id))
        await db.flush()


@router.post("/logout", status_code=204)
async def logout(request: Request, db: DBSession, data: RefreshRequest | None = None) -> None:
    auth = request.headers.get("Authorization", "").split()
    claims = _decode(auth[1], "access") if len(auth) == 2 and auth[0].lower() == "bearer" else None
    token = data.refresh_token.get_secret_value() if data else None
    use_refresh = claims is None and token is not None
    if use_refresh:
        claims = _decode(token, "refresh")
    if claims is None:
        return
    user_id, session_id, version = claims
    session = await db.scalar(select(AuthSession).where(AuthSession.id == session_id,
                            AuthSession.user_id == user_id, AuthSession.session_version == version).with_for_update())
    if session is None or session.revoked_at is not None:
        return
    if use_refresh and not hmac.compare_digest(session.refresh_digest, token_digest(token)):
        return
    session.revoked_at = datetime.now(UTC)
    db.add(SecurityEvent(kind="session_signed_out", user_id=user_id))
    await db.flush()
