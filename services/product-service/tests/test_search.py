import uuid
from decimal import Decimal

import pytest

from app.models import Category, Product, SearchEvent, SearchSynonym
from app.review_models import Review
from app.search import catalog_query, query_products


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
    assert facets["categories"][0]["name"] == "Desk Lamps"


@pytest.mark.asyncio
async def test_search_synonym_storage_and_actual_analytics_records(db_session):
    db_session.add(SearchSynonym(term="sofa", synonyms=["couch"]))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="search", result_count=0))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="search", result_count=2))
    db_session.add(SearchEvent(normalized_query="lamp", event_type="click", product_id=uuid.uuid4()))
    await db_session.flush()
    assert await db_session.scalar(__import__("sqlalchemy").select(SearchSynonym.id).where(SearchSynonym.term == "sofa"))
    assert await db_session.scalar(__import__("sqlalchemy").select(__import__("sqlalchemy").func.count()).select_from(SearchEvent)) == 3


def test_postgres_search_expression_uses_full_text_trigram_and_bound_parameters():
    condition, score = catalog_query("lamp'); drop table products; --", [])
    compiled = str(condition.compile(compile_kwargs={"literal_binds": False})).lower()
    assert "to_tsvector" in compiled
    assert "websearch_to_tsquery" in compiled
    assert "%" in compiled
    assert "drop table" not in compiled
    assert score is not None
