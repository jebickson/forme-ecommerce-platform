import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.config import settings
from app.models import User
from app.services.auth import create_access_token, create_refresh_token
from jose import jwt
from pydantic import SecretStr


@pytest.mark.asyncio
async def test_internal_support_directory_checks_active_roles(client, db_session, monkeypatch):
    def account(name, active=True):
        return User(id=uuid.uuid4(), email=f"{name}@example.test", hashed_password="unused",
                    first_name=name, last_name="Test", is_active=active)

    admin, agent, inactive, customer = (
        account("Admin"), account("Agent"), account("Inactive", False), account("Customer"),
    )
    db_session.add_all([admin, agent, inactive, customer])
    await db_session.flush()
    monkeypatch.setattr(settings, "user_service_token", SecretStr("test-service-token"))
    monkeypatch.setattr(settings, "admin_user_ids", f"{admin.id},{inactive.id},not-a-uuid")
    monkeypatch.setattr(settings, "support_agent_user_ids", f"{agent.id},{admin.id}")
    path = "/internal/users/support-recipients"
    assert (await client.get(path)).status_code == 401
    headers = {"X-Internal-Service-Token": "test-service-token"}
    for assignment, expected in [(None, admin), (agent, agent), (customer, admin), (inactive, admin)]:
        response = await client.get(path, headers=headers, params={"assigned_to": str(assignment.id)} if assignment else {})
        assert response.status_code == 200
        assert response.json() == {"items": [str(expected.id)]}
    inventory_path = "/internal/users/inventory-recipients"
    assert (await client.get(inventory_path)).status_code == 401
    assert (await client.get(inventory_path, headers=headers)).json() == {"items": [str(admin.id)]}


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
