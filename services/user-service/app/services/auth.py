from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import bcrypt
from jose import jwt

from app.config import settings


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        # bcrypt rejects oversized inputs and invalid legacy hashes.
        return False


def create_access_token(user_id: str, session_version: int = 0, *, session_id: UUID | None = None) -> str:
    now = datetime.now(UTC)
    expire = now + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload = {
        "sub": user_id,
        "exp": expire,
        "iat": now,
        "type": "access",
        "sv": session_version,
    }
    if session_id is not None:
        payload["sid"] = str(session_id)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_refresh_token(
    user_id: str, session_version: int = 0, *, session_id: UUID | None = None,
    expires_at: datetime | None = None,
) -> str:
    now = datetime.now(UTC)
    expire = expires_at or now + timedelta(days=settings.refresh_token_expire_days)
    payload = {
        "sub": user_id,
        "exp": expire,
        "iat": now,
        "jti": str(uuid4()),
        "type": "refresh",
        "sv": session_version,
    }
    if session_id is not None:
        payload["sid"] = str(session_id)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
