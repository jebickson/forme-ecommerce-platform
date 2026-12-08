import uuid

import pytest
from app.models import AdminAuditLog
from sqlalchemy import select


@pytest.mark.asyncio
async def test_admin_product_and_category_changes_are_authorized_and_audited(
    client,
    db_session,
    auth_headers,
):
    payload = {
        "name": "Dashboard lamp",
        "description": "A test product",
        "sku": f"ADMIN-{uuid.uuid4().hex[:8]}",
        "price": 84.50,
        "stock_quantity": 2,
        "category_id": None,
        "image_urls": ["https://example.test/lamp.jpg"],
    }
    product = await client.post("/products", json=payload, headers=auth_headers)
    category = await client.post(
        "/categories",
        json={
            "name": f"Admin category {uuid.uuid4().hex[:6]}",
            "description": "Test category",
            "image_url": "https://example.test/category.jpg",
        },
        headers=auth_headers,
    )
    metrics = await client.get("/admin/products/metrics", headers=auth_headers)

    assert product.status_code == 201
    assert category.status_code == 201
    assert category.json()["image_url"] == "https://example.test/category.jpg"
    assert metrics.status_code == 200
    assert metrics.json()["low_stock_products"] >= 1
    product_path = f"/products/{product.json()['id']}"
    stale = await client.patch(
        product_path, json={"stock_quantity": 8, "expected_stock_quantity": 1},
        headers=auth_headers,
    )
    assert stale.status_code == 409
    updated = await client.patch(
        product_path, json={"stock_quantity": 8, "expected_stock_quantity": 2, "stock_adjustment_reason": "Counted incoming stock"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["stock_quantity"] == 8
    logs = list((await db_session.scalars(select(AdminAuditLog))).all())
    assert {log.action for log in logs} == {"product.created", "category.created", "product.updated"}


@pytest.mark.asyncio
async def test_customer_cannot_create_products(client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.config import settings
    from jose import jwt

    user_id = uuid.uuid4()
    monkeypatch.setattr(settings, "admin_user_ids", "")
    token = jwt.encode(
        {
            "sub": str(user_id),
            "type": "access",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    response = await client.post(
        "/products",
        json={
            "name": "Denied product",
            "sku": "DENIED-001",
            "price": 1,
            "stock_quantity": 1,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
