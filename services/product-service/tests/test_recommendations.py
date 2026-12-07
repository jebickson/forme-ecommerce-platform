import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.models import Category, Product, ProductInteraction
from app.recommendations import RecommendationService


@pytest.mark.asyncio
async def test_tfidf_similarity_uses_category_tags_attributes_and_excludes_unavailable(db_session):
    category = Category(name="Lighting", description="Warm home illumination")
    db_session.add(category)
    await db_session.flush()
    source = Product(name="Oak table lamp", sku="REC-LAMP", description="Hand finished bedside light", category_id=category.id, price=100, stock_quantity=3, image_urls=[], tags=["oak", "lighting"], attributes={"material": "solid oak", "finish": "natural"})
    similar = Product(name="Oak desk light", sku="REC-DESK", description="Warm illumination for a reading desk", category_id=category.id, price=120, stock_quantity=2, image_urls=[], tags=["oak", "lighting"], attributes={"material": "oak", "finish": "natural"})
    unavailable = Product(name="Oak floor lamp", sku="REC-FLOOR", description="Oak lighting", category_id=category.id, price=150, stock_quantity=0, image_urls=[], tags=["oak"], attributes={})
    unrelated = Product(name="Stoneware bowl", sku="REC-BOWL", description="Ceramic serving bowl", price=40, stock_quantity=1, image_urls=[], tags=["ceramic"], attributes={"material": "stoneware"})
    db_session.add_all([source, similar, unavailable, unrelated])
    await db_session.commit()

    result = await RecommendationService(db_session, None).similar(source.id, limit=3)

    assert result
    assert result[0].id == similar.id
    assert unavailable.id not in {product.id for product in result}


@pytest.mark.asyncio
async def test_personalized_recommendations_are_customer_scoped_and_use_purchase_behavior(db_session, monkeypatch):
    customer = uuid.uuid4()
    other_customer = uuid.uuid4()
    viewed = Product(name="Linen cushion", sku="REC-CUSHION", description="Soft woven linen cushion", price=50, stock_quantity=4, image_urls=[], tags=["linen", "soft"])
    candidate = Product(name="Linen throw", sku="REC-THROW", description="Soft woven linen throw", price=80, stock_quantity=2, image_urls=[], tags=["linen", "soft"])
    other_view = Product(name="Steel planter", sku="REC-PLANTER", description="Outdoor metal planter", price=90, stock_quantity=2, image_urls=[], tags=["metal", "garden"])
    db_session.add_all([viewed, candidate, other_view])
    await db_session.flush()
    db_session.add_all([
        ProductInteraction(user_id=customer, product_id=viewed.id, event_type="view", created_at=datetime.now(UTC)),
        ProductInteraction(user_id=other_customer, product_id=other_view.id, event_type="view", created_at=datetime.now(UTC)),
    ])
    await db_session.commit()
    service = RecommendationService(db_session, None)

    async def purchases(user_id):
        return [viewed.id] if user_id == customer else [other_view.id]

    async def wishlist(_token):
        return []

    async def co_purchase(product_ids):
        assert product_ids == [viewed.id]
        return {candidate.id: 1.0}

    async def internal_data(_url, **_kwargs):
        return {"items": []}

    monkeypatch.setattr(service, "_purchase_ids", purchases)
    monkeypatch.setattr(service, "_wishlist_ids", wishlist)
    monkeypatch.setattr(service, "_co_purchase_scores", co_purchase)
    monkeypatch.setattr(service, "_service_json", internal_data)

    result = await service.personalized(customer, "customer-token", 4)
    ids = [product.id for product in result["items"]]
    assert result["personalized"] is True
    assert ids[0] == candidate.id


@pytest.mark.asyncio
async def test_recent_view_history_is_isolated_by_authenticated_customer(client, db_session):
    from jose import jwt
    from app.config import settings

    first_user, second_user = uuid.uuid4(), uuid.uuid4()
    first_product = Product(name="First account item", sku="REC-FIRST", price=10, stock_quantity=1, image_urls=[])
    second_product = Product(name="Second account item", sku="REC-SECOND", price=10, stock_quantity=1, image_urls=[])
    db_session.add_all([first_product, second_product])
    await db_session.flush()
    db_session.add_all([
        ProductInteraction(user_id=first_user, product_id=first_product.id, event_type="view"),
        ProductInteraction(user_id=second_user, product_id=second_product.id, event_type="view"),
    ])
    await db_session.commit()

    def headers(user_id):
        token = jwt.encode({"sub": str(user_id), "type": "access", "exp": datetime.now(UTC) + timedelta(minutes=5)}, settings.secret_key, algorithm=settings.algorithm)
        return {"Authorization": f"Bearer {token}"}

    first = await client.get("/recommendations/recently-viewed", headers=headers(first_user))
    second = await client.get("/recommendations/recently-viewed", headers=headers(second_user))
    assert [item["id"] for item in first.json()["items"]] == [str(first_product.id)]
    assert [item["id"] for item in second.json()["items"]] == [str(second_product.id)]


@pytest.mark.asyncio
async def test_new_customer_uses_real_popularity_fallback_and_opt_out_skips_personal_signals(db_session, monkeypatch):
    popular = Product(name="Popular chair", sku="REC-CHAIR", price=200, stock_quantity=2, image_urls=[])
    db_session.add(popular)
    await db_session.commit()
    service = RecommendationService(db_session, None)
    calls = {"purchase": 0}

    async def empty_purchases(_user):
        calls["purchase"] += 1
        return []

    async def empty_wishlist(_token):
        return []

    async def popularity(limit):
        return [popular][:limit]

    monkeypatch.setattr(service, "_purchase_ids", empty_purchases)
    monkeypatch.setattr(service, "_wishlist_ids", empty_wishlist)
    monkeypatch.setattr(service, "trending", popularity)
    monkeypatch.setattr(service, "preference", lambda _user: _true())

    fallback = await service.personalized(uuid.uuid4(), "token", 4)
    assert fallback["personalized"] is False
    assert fallback["items"][0].id == popular.id

    async def disabled(_user):
        return False

    monkeypatch.setattr(service, "preference", disabled)
    calls["purchase"] = 0
    opted_out = await service.personalized(uuid.uuid4(), "token", 4)
    assert opted_out["disabled"] is True
    assert calls["purchase"] == 0


async def _true():
    return True


@pytest.mark.asyncio
async def test_recommendation_cache_round_trip(db_session, monkeypatch):
    class MemoryRedis:
        value = None

        async def get(self, _key):
            return self.value

        async def set(self, _key, value, ex):
            assert ex > 0
            self.value = value

    product = Product(name="Trending item", sku="REC-TREND", price=25, stock_quantity=1, image_urls=[])
    db_session.add(product)
    await db_session.commit()
    service = RecommendationService(db_session, MemoryRedis())
    calls = 0

    async def actual_sales(_url, **_kwargs):
        nonlocal calls
        calls += 1
        return {"items": [{"product_id": str(product.id), "quantity": 4}]}

    monkeypatch.setattr(service, "_service_json", actual_sales)
    first = await service.trending(2)
    second = await service.trending(2)
    assert [p.id for p in first] == [p.id for p in second] == [product.id]
    assert calls == 1


@pytest.mark.asyncio
async def test_recommendation_admin_api_rejects_normal_customer(client, monkeypatch):
    from jose import jwt
    from app.config import settings

    customer = uuid.uuid4()
    monkeypatch.setattr(settings, "admin_user_ids", "")
    token = jwt.encode({"sub": str(customer), "type": "access", "exp": datetime.now(UTC) + timedelta(minutes=5)}, settings.secret_key, algorithm=settings.algorithm)
    response = await client.get("/admin/recommendations", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
