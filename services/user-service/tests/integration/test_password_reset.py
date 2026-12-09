import uuid
from datetime import UTC, datetime, timedelta

import pytest
import jwt
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.config import settings
from app.dependencies import get_redis
from app.main import app
from app.models import PasswordReset, User, UserOutboxEvent
from app.routers import password_reset


class RateCounters:
    def __init__(self):
        self.counts = {}

    async def eval(self, _script, _keys, key, seconds):
        assert seconds == 900
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]


@pytest.fixture
def recovery(monkeypatch, client):
    monkeypatch.setattr(settings, "password_reset_signing_key", SecretStr("test-signing-key-" * 3))
    monkeypatch.setattr(settings, "password_reset_mail_token", SecretStr("test-mail-token-" * 3))
    monkeypatch.setattr(password_reset, "REQUEST_MIN_SECONDS", 0)
    counters = RateCounters()
    app.dependency_overrides[get_redis] = lambda: counters
    return client


@pytest.fixture
async def account(recovery, db_session):
    email = f"recovery-{uuid.uuid4().hex}@example.com"
    response = await recovery.post("/auth/register", json={
        "email": email, "first_name": "Recovery", "last_name": "Test", "password": "OldPass123",
    })
    assert response.status_code == 201
    user_id = uuid.UUID(response.json()["id"])
    yield email, user_id
    await db_session.rollback()
    await db_session.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))
    await db_session.execute(delete(UserOutboxEvent).where(
        UserOutboxEvent.payload["user_id"].as_string() == str(user_id),
    ))
    await db_session.execute(delete(User).where(User.id == user_id))
    await db_session.commit()


async def latest_reset(session, user_id):
    return await session.scalar(select(PasswordReset).where(
        PasswordReset.user_id == user_id, PasswordReset.invalidated_at.is_(None),
    ))


async def delivery(client, reset_id):
    return await client.get(
        f"/internal/password-resets/{reset_id}/delivery",
        headers={"X-Password-Reset-Mail-Token": settings.password_reset_mail_token.get_secret_value()},
    )


@pytest.mark.asyncio
async def test_password_reset_invalidates_sessions_for_customer_and_admin(
    recovery, account, db_session, monkeypatch,
):
    email, user_id = account
    login = await recovery.post("/auth/login", data={"username": email, "password": "OldPass123"})
    old = login.json()
    access = {"Authorization": "Bearer " + old["access_token"]}
    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    assert (await recovery.get("/auth/session", headers=access)).status_code == 204
    assert (await recovery.get("/admin/users/session", headers=access)).status_code == 200

    registered = await recovery.post("/auth/password-reset/request", json={"email": email})
    unknown = await recovery.post("/auth/password-reset/request", json={"email": "unknown@example.com"})
    assert registered.status_code == unknown.status_code == 202
    assert registered.json() == unknown.json()
    first = await latest_reset(db_session, user_id)
    await recovery.post("/auth/password-reset/request", json={"email": email})
    assert (await delivery(recovery, first.id)).status_code == 404
    reset = await latest_reset(db_session, user_id)
    assert reset.id != first.id
    assert 895 < (reset.expires_at - datetime.now(UTC)).total_seconds() <= 900
    assert (await recovery.get(f"/internal/password-resets/{reset.id}/delivery")).status_code == 401
    link_details = await delivery(recovery, reset.id)
    assert link_details.json()["email"] == email
    assert link_details.headers["cache-control"] == "no-store"
    token = link_details.json()["token"]
    assert token != reset.token_digest
    assert reset.token_digest == password_reset._digest(token)
    events = (await db_session.scalars(select(UserOutboxEvent).where(
        UserOutboxEvent.payload["user_id"].as_string() == str(user_id),
    ))).all()
    assert all(token not in str(event.payload) for event in events)

    confirmation = {"token": token, "password": "NewPass123", "confirm_password": "NewPass123"}
    assert (await recovery.post("/auth/password-reset/confirm", json={
        **confirmation, "token": "a" * 64,
    })).status_code == 400
    assert (await recovery.post("/auth/password-reset/confirm", json=confirmation)).status_code == 200
    assert (await recovery.post("/auth/password-reset/confirm", json=confirmation)).status_code == 400
    assert (await delivery(recovery, reset.id)).status_code == 404
    assert (await recovery.get("/auth/session", headers=access)).status_code == 401
    assert (await recovery.get("/admin/users/session", headers=access)).status_code == 401
    assert (await recovery.post("/auth/login", data={"username": email, "password": "OldPass123"})).status_code == 401

    new = (await recovery.post("/auth/login", data={"username": email, "password": "NewPass123"})).json()
    new_access = {"Authorization": "Bearer " + new["access_token"]}
    assert (await recovery.get("/auth/session", headers=new_access)).status_code == 204
    assert (await recovery.get("/admin/users/session", headers=new_access)).status_code == 200
    assert jwt.decode(new["refresh_token"], options={"verify_signature": False})["sv"] > jwt.decode(
        old["refresh_token"], options={"verify_signature": False}
    )["sv"]
    assert (await recovery.get("/auth/session", headers={
        "Authorization": "Bearer " + old["refresh_token"],
    })).status_code == 401
    assert await db_session.scalar(select(UserOutboxEvent.id).where(
        UserOutboxEvent.event_key == f"account.password_changed.v1:{reset.id}",
    )) is not None


@pytest.mark.asyncio
async def test_expired_link_and_rate_limited_requests(recovery, account, db_session):
    email, user_id = account
    for _ in range(5):
        assert (await recovery.post("/auth/password-reset/request", json={"email": email})).status_code == 202
    reset = await latest_reset(db_session, user_id)
    limited = await recovery.post("/auth/password-reset/request", json={"email": email})
    assert limited.status_code == 202
    assert reset.id == (await latest_reset(db_session, user_id)).id
    await db_session.execute(update(PasswordReset).where(PasswordReset.id == reset.id).values(
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
    ))
    await db_session.commit()
    assert (await delivery(recovery, reset.id)).status_code == 404
    response = await recovery.post("/auth/password-reset/confirm", json={
        "token": password_reset._token(reset.id), "password": "NewPass123", "confirm_password": "NewPass123",
    })
    assert response.status_code == 400
    assert (await recovery.post("/auth/login", data={"username": email, "password": "OldPass123"})).status_code == 200
