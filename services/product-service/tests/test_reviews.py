from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from jose import jwt

from app.config import settings
from app.models import Product


def headers_for(user):
    token = jwt.encode({"sub": str(user), "type": "access",
                        "exp": datetime.now(UTC) + timedelta(minutes=5)},
                       settings.secret_key, algorithm=settings.algorithm)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_review_lifecycle(client, db_session, auth_headers, monkeypatch):
    product = Product(name="Linen", sku="REVIEW-TEST", price=100, stock_quantity=5, image_urls=[])
    db_session.add(product)
    await db_session.commit()
    owner = headers_for(uuid4())
    other = headers_for(uuid4())
    collection = f"/reviews/products/{product.id}"
    payload = {"order_id": str(uuid4()), "rating": 5, "title": "Soft fabric", "description": "The fabric feels soft."}

    async def denied(*args):
        raise HTTPException(403, "Delivered purchase required.")

    monkeypatch.setattr("app.routers.reviews.check_purchase", denied)
    assert (await client.post(collection, headers=owner, json=payload)).status_code == 403

    async def eligible(*args):
        pass

    monkeypatch.setattr("app.routers.reviews.check_purchase", eligible)
    assert (await client.post(collection, headers=owner, json={**payload, "rating": 6})).status_code == 422
    created = await client.post(collection, headers=owner, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["verified_purchase"] is True
    assert (await client.post(collection, headers=owner, json=payload)).status_code == 409
    review_id = created.json()["id"]
    review = f"/reviews/{review_id}"
    moderate = f"/reviews/moderation/{review_id}"
    publish = {"status": "published", "response": "Thank you for your feedback."}
    assert (await client.get(collection + "/summary")).json()["total"] == 0
    assert (await client.patch(moderate, headers=other, json=publish)).status_code == 403
    assert (await client.put(review, headers=other, json=payload)).status_code == 404
    assert (await client.delete(review, headers=other)).status_code == 404
    assert (await client.patch(moderate, headers=auth_headers, json=publish)).status_code == 200
    assert len((await client.get(moderate + "/audit", headers=auth_headers)).json()) == 1
    assert (await client.get(collection + "/summary")).json() == {
        "average": 5.0, "total": 1, "distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 1},
    }
    assert (await client.put(review + "/helpful", headers=owner)).status_code == 403
    for _ in range(2):
        assert (await client.put(review + "/helpful", headers=other)).status_code == 204
    assert (await client.get(collection + "?rating=5&sort=helpful")).json()["items"][0]["helpful"] == 1
    assert (await client.get(collection + "?rating=1")).json()["items"] == []
    edited = await client.put(review, headers=owner, json={**payload, "rating": 3})
    assert edited.json()["status"] == "pending"
    assert (await client.get(collection + "/summary")).json()["total"] == 0
    for status in ("rejected", "published", "hidden"):
        assert (await client.patch(moderate, headers=auth_headers, json={"status": status})).json()["status"] == status
    assert (await client.get(collection)).json()["items"] == []
    assert (await client.delete(review, headers=owner)).status_code == 204
    assert (await client.get("/reviews/mine", headers=owner)).json()["items"] == []
