from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.config import settings
from app.services import mfa


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def register(client):
    email = f"security-{uuid4().hex}@example.com"
    password = "SecurePass1"
    response = await client.post("/auth/register", json={
        "email": email, "password": password, "first_name": "Security", "last_name": "Test",
    })
    assert response.status_code == 201
    return response.json()["id"], {"username": email, "password": password}


async def login(client, credentials):
    response = await client.post("/auth/login", data=credentials)
    assert response.status_code == 200
    return response.json()


async def test_refresh_replaces_credentials_and_reuse_revokes_family(client):
    _, credentials = await register(client)
    first = await login(client, credentials)
    old = {"refresh_token": first["refresh_token"]}
    rotated = await client.post("/auth/refresh", json=old)
    assert rotated.status_code == 200
    second = rotated.json()
    token = second["access_token"]
    assert second["refresh_token"] != first["refresh_token"]
    assert (await client.get("/auth/session", headers=bearer(token))).status_code == 204
    assert (await client.post("/auth/refresh", json=old)).status_code == 401
    assert (await client.get("/auth/session", headers=bearer(token))).status_code == 401


async def test_login_throttle_and_validation_keep_credentials_out_of_responses(client):
    _, credentials = await register(client)
    invalid = {**credentials, "password": "WrongPassword1"}
    for _ in range(10):
        result = await client.post("/auth/login", data=invalid)
        assert result.status_code == 401
    blocked = await client.post("/auth/login", data=invalid)
    assert blocked.status_code == 429 and blocked.headers.get("Retry-After")
    invalid_refresh = "never-echo-security-validation-test"
    response = await client.post("/auth/refresh", json={"refresh_token": invalid_refresh * 5000})
    assert response.status_code == 413
    assert invalid_refresh not in response.text


async def test_expired_access_requires_refresh(client, monkeypatch):
    _, credentials = await register(client)
    with monkeypatch.context() as config:
        config.setattr(settings, "access_token_expire_minutes", -1)
        tokens = await login(client, credentials)
    assert (await client.get("/auth/session", headers=bearer(tokens["access_token"]))).status_code == 401
    renewed = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert renewed.status_code == 200
    assert (await client.get("/auth/session", headers=bearer(renewed.json()["access_token"]))).status_code == 204


async def test_admin_mfa_enrollment_revokes_sibling_and_recovery_code_is_single_use(client, monkeypatch):
    class AuthenticatorClock(datetime):
        current = datetime.now(UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz) if tz else cls.current.replace(tzinfo=None)

    monkeypatch.setattr(mfa, "datetime", AuthenticatorClock)
    user_id, credentials = await register(client)
    monkeypatch.setattr(settings, "admin_user_ids", user_id)
    primary = bearer((await login(client, credentials))["access_token"])
    sibling = bearer((await login(client, credentials))["access_token"])
    start = await client.post("/admin/security/mfa/setup", headers=primary, json={"password": credentials["password"]})
    assert start.status_code == 200
    secret = start.json()["secret"]
    code = mfa._totp(secret, int(AuthenticatorClock.current.timestamp()) // 30)
    result = await client.post("/admin/security/mfa/confirm", headers=primary, json={"code": code})
    assert result.status_code == 200
    recovery = result.json()["recovery_codes"]
    assert len(recovery) == 8
    assert (await client.get("/auth/session", headers=sibling)).status_code == 401
    assert (await client.post("/auth/login", data=credentials)).status_code == 401
    AuthenticatorClock.current += timedelta(seconds=30)
    authenticator_code = mfa._totp(secret, int(AuthenticatorClock.current.timestamp()) // 30)
    await login(client, {**credentials, "otp": authenticator_code})
    assert (await client.post("/auth/login", data={**credentials, "otp": authenticator_code})).status_code == 401
    await login(client, {**credentials, "otp": recovery[0]})
    assert (await client.post("/auth/login", data={**credentials, "otp": recovery[0]})).status_code == 401
    assert (await client.request("DELETE", "/admin/security/mfa", headers=primary, json={"password": credentials["password"], "code": recovery[1]})).status_code == 204
