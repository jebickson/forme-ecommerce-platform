import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.config import settings
from app.models import User
from app.services.auth import create_access_token, create_refresh_token
from jose import jwt


@pytest.mark.asyncio
async def test_customer_listing_requires_allowlisted_admin_and_omits_password(
    client,
    db_session,
    monkeypatch,
):
    user = User(
        id=uuid.uuid4(),
        email="admin@example.com",
        hashed_password="must-not-leak",
        first_name="Admin",
        last_name="User",
        is_active=True,
        is_verified=True,
    )
    customer = User(
        id=uuid.uuid4(),
        email="customer@example.com",
        hashed_password="also-must-not-leak",
        first_name="Test",
        last_name="Customer",
        is_active=True,
        is_verified=False,
    )
    db_session.add_all([user, customer])
    await db_session.flush()
    token = jwt.encode(
        {
            "sub": str(user.id),
            "type": "access",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(settings, "admin_user_ids", "")
    forbidden = await client.get("/admin/users", headers=headers)
    assert forbidden.status_code == 403
    assert (await client.get("/admin/users/session", headers=headers)).status_code == 403
    assert (await client.get(f"/users/{customer.id}", headers=headers)).status_code == 404
    assert (await client.get(f"/admin/users/{customer.id}", headers=headers)).status_code == 403

    monkeypatch.setattr(settings, "admin_user_ids", str(user.id))
    for rejected_token in (create_refresh_token(str(user.id)), create_access_token("invalid-id")):
        invalid = await client.get(
            "/admin/users/session",
            headers={"Authorization": f"Bearer {rejected_token}"},
        )
        assert invalid.status_code == 401

    response = await client.get("/admin/users?q=customer", headers=headers)
    metrics = await client.get("/admin/users/metrics", headers=headers)

    session = await client.get("/admin/users/session", headers=headers)
    detail = await client.get(f"/admin/users/{customer.id}", headers=headers)
    assert session.json()["id"] == str(user.id)
    assert detail.status_code == 200
    assert detail.json()["id"] == str(customer.id)
    assert "hashed_password" not in detail.json()
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == str(customer.id)
    assert "hashed_password" not in response.json()["items"][0]
    assert metrics.json()["total_customers"] == 2
