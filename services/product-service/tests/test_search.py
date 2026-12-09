import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models import Category, Product, SearchEvent, SearchSynonym
from app.review_models import Review
from app.search import catalog_query, invalidate_search_suggestions, query_products


@pytest.mark.asyncio
async def test_partial_case_insensitive_search_and_bound_injection(db_session):
    product = Product(name="Ceramic Table Lamp", sku="LAMP-1", price=Decimal("1200"), stock_quantity=4)
    db_session.add(product)
    await db_session.flush()

    matches, total, _ = await query_products(
        db_session, query="  CeRaMiC   ", category_id=None, subcategory_id=None,
        min_price=None, max_price=None, min_rating=None, availability=None,
        discounted=None, sort="relevance", attributes={}, offset=0, limit=20,
    )
    assert total == 1
    assert matches[0].id == product.id

    matches, total, _ = await query_products(
        db_session, query="' OR 1=1 --", category_id=None, subcategory_id=None,
        min_price=None, max_price=None, min_rating=None, availability=None,
        discounted=None, sort="relevance", attributes={}, offset=0, limit=20,
    )
    assert total == 0
    assert matches == []


@pytest.mark.asyncio
async def test_combined_category_stock_sale_rating_and_attributes(db_session):
    parent = Category(name="Lighting")
    child = Category(name="Desk Lamps", parent_id=None)
    db_session.add_all([parent, child])
    await db_session.flush()
    child.parent_id = parent.id
    wanted = Product(name="Oak Desk Lamp", sku="OAK-1", price=Decimal("100"), compare_at_price=Decimal("150"), stock_quantity=3, category_id=child.id, attributes={"material": "oak"})
    excluded = Product(name="Oak Floor Lamp", sku="OAK-2", price=Decimal("100"), compare_at_price=Decimal("160"), stock_quantity=0, category_id=child.id, attributes={"material": "steel"})
    db_session.add_all([wanted, excluded])
    await db_session.flush()
    db_session.add(Review(user_id=uuid.uuid4(), product_id=wanted.id, order_id=uuid.uuid4(), rating=5, title="Lovely", description="A very good lamp", status="published"))
    await db_session.commit()

    results, total, facets = await query_products(
        db_session, query="lamp", category_id=parent.id, subcategory_id=child.id,
        min_price=Decimal("50"), max_price=Decimal("120"), min_rating=4,
        availability="in_stock", discounted=True, sort="rating", attributes={"material": "oak"}, offset=0, limit=20,
    )
    assert total == 1
    assert results[0].id == wanted.id
    assert results[0].rating_average == 5
    assert results[0].rating_count == 1
    assert facets["categories"][0]["name"] == "Desk Lamps"
    assert facets["ratings"][-1] == {"rating": 5, "count": 1}
    assert facets["availability"] == {"in_stock": 1, "out_of_stock": 0}


@pytest.mark.asyncio
async def test_search_synonym_storage_and_actual_analytics_records(db_session):
    db_session.add(SearchSynonym(term="sofa", synonyms=["couch"]))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="search", result_count=0))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="search", result_count=2))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="click", product_id=uuid.uuid4()))
    await db_session.flush()
    assert await db_session.scalar(__import__("sqlalchemy").select(SearchSynonym.id).where(SearchSynonym.term == "sofa"))
    assert await db_session.scalar(__import__("sqlalchemy").select(__import__("sqlalchemy").func.count()).select_from(SearchEvent)) == 3


@pytest.mark.asyncio
async def test_synonym_expansion_and_visibility_are_applied(db_session):
    from app.search import synonym_terms

    db_session.add(SearchSynonym(term="sofa", synonyms=["couch"]))
    visible = Product(name="Lounge sofa", sku="SOFA-1", price=Decimal("500"), stock_quantity=2)
    hidden = Product(name="Couch cover", sku="SOFA-2", price=Decimal("300"), stock_quantity=2, is_published=False)
    db_session.add_all([visible, hidden])
    await db_session.flush()
    assert await synonym_terms(db_session, "new couch") == ["sofa", "couch"]
    public, total, _ = await query_products(
        db_session, query=None, category_id=None, subcategory_id=None, min_price=None,
        max_price=None, min_rating=None, availability=None, discounted=None,
        sort="newest", attributes={}, offset=0, limit=20,
    )
    assert total == 1
    assert public[0].id == visible.id
    admin_view, admin_total, _ = await query_products(
        db_session, query=None, category_id=None, subcategory_id=None, min_price=None,
        max_price=None, min_rating=None, availability=None, discounted=None,
        sort="newest", attributes={}, offset=0, limit=20, include_unpublished=True,
    )
    assert admin_total == 2
    assert {product.id for product in admin_view} == {visible.id, hidden.id}


@pytest.mark.asyncio
async def test_search_analytics_endpoint_requires_admin(client: AsyncClient, auth_headers):
    anonymous = await client.get("/admin/search/analytics")
    assert anonymous.status_code == 401
    allowed = await client.get("/admin/search/analytics", headers=auth_headers)
    assert allowed.status_code == 200
    assert allowed.json()["period_days"] == 30


@pytest.mark.asyncio
async def test_search_synonym_and_promotion_admin_endpoints(client: AsyncClient, auth_headers, db_session):
    empty = await client.get("/admin/search/synonyms", headers=auth_headers)
    assert empty.status_code == 200 and empty.json() == []
    saved = await client.put("/admin/search/synonyms", headers=auth_headers, json={"term": "sofa", "synonyms": ["couch"]})
    assert saved.status_code == 200
    assert saved.json() == {"term": "sofa", "synonyms": ["couch"]}
    assert (await client.get("/admin/search/synonyms", headers=auth_headers)).json() == [{"term": "sofa", "synonyms": ["couch"]}]
    assert (await client.delete("/admin/search/synonyms/sofa", headers=auth_headers)).status_code == 204

    product = Product(name="Search promoted lamp", sku="SEARCH-PROMO", price=Decimal("100"), stock_quantity=1)
    db_session.add(product)
    await db_session.flush()
    assert (await client.put(f"/admin/search/promotions/{product.id}", headers=auth_headers)).status_code == 204
    listed = await client.get("/admin/search/promotions", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == str(product.id)
    assert (await client.delete(f"/admin/search/promotions/{product.id}", headers=auth_headers)).status_code == 204
    assert (await client.get("/admin/search/promotions", headers=auth_headers)).json() == []


@pytest.mark.asyncio
async def test_search_suggestion_cache_invalidation_uses_only_search_keys():
    class FakeCache:
        def __init__(self):
            self.keys = ["product-search:suggest:lamp", "product-search:suggest:chair", "rec:v1:trending:8"]
            self.deleted = []

        async def scan_iter(self, *, match: str, count: int):
            assert match == "product-search:suggest:*"
            assert count == 100
            for key in self.keys:
                if key.startswith("product-search:suggest:"):
                    yield key

        async def delete(self, *keys):
            self.deleted.extend(keys)

    cache = FakeCache()
    await invalidate_search_suggestions(cache)
    assert set(cache.deleted) == {"product-search:suggest:lamp", "product-search:suggest:chair"}
    assert "rec:v1:trending:8" not in cache.deleted


def test_postgres_search_expression_uses_full_text_trigram_and_bound_parameters():
    condition, score = catalog_query("lamp'); drop table products; --", [])
    compiled = str(condition.compile(compile_kwargs={"literal_binds": False})).lower()
    assert "to_tsvector" in compiled
    assert "websearch_to_tsquery" in compiled
    assert "%" in compiled
    assert "drop table" not in compiled
    assert score is not None
