"""Lightweight PostgreSQL catalog search and filtering helpers."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Text, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Product, ProductInteraction, SearchEvent, SearchPromotion, SearchSynonym
from app.review_models import Review
from app.schemas import ProductResponse


def normalize_query(value: str | None) -> str:
    return " ".join((value or "").split())[:200]


async def invalidate_search_suggestions(cache: Any | None) -> None:
    """Remove cached autocomplete cards after catalog or category changes."""
    if cache is None:
        return
    try:
        batch: list[str] = []
        async for key in cache.scan_iter(match="product-search:suggest:*", count=100):
            batch.append(key)
            if len(batch) == 100:
                await cache.delete(*batch)
                batch.clear()
        if batch:
            await cache.delete(*batch)
    except Exception:
        # Cache invalidation must not roll back a successful catalog update.
        return


async def synonym_terms(session: AsyncSession, query: str) -> list[str]:
    if not query:
        return []
    rows = (await session.execute(select(SearchSynonym.term, SearchSynonym.synonyms))).all()
    terms: list[str] = []
    lowered = query.casefold()
    for term, synonyms in rows:
        candidates = [str(term), *(str(item) for item in (synonyms or []))]
        if any(re.search(rf"(?<!\w){re.escape(candidate.casefold())}(?!\w)", lowered) for candidate in candidates):
            terms.extend(candidates)
    return list(dict.fromkeys(term.strip() for term in terms if term.strip()))[:20]


def catalog_query(query: str | None, terms: list[str] | None = None):
    """Return a bound-parameter SQL search expression with FTS and trigram ranking."""
    if not query:
        return None, 0
    query = normalize_query(query)
    # Keep this expression aligned with ix_products_search_vector so PostgreSQL can use its GIN index.
    text_fields = (
        func.coalesce(Product.name, "") + " "
        + func.coalesce(Product.description, "") + " "
        + func.coalesce(Product.sku, "") + " "
        + func.coalesce(cast(Product.tags, Text), "") + " "
        + func.coalesce(cast(Product.attributes, Text), "")
    )
    ts_document = func.to_tsvector("simple", text_fields)
    query_terms = list(dict.fromkeys([query, *(terms or [])]))
    ts_queries = [func.websearch_to_tsquery("simple", term) for term in query_terms]
    fts_match = or_(*(ts_document.op("@@")(tsq) for tsq in ts_queries))
    pattern_match = or_(
        Product.name.ilike(f"%{query}%"),
        Product.description.ilike(f"%{query}%"),
        Product.sku.ilike(f"%{query}%"),
        cast(Product.tags, Text).ilike(f"%{query}%"),
        cast(Product.attributes, Text).ilike(f"%{query}%"),
        Category.name.ilike(f"%{query}%"),
    )
    fuzzy = Product.name.op("%") (query)
    score = func.greatest(
        func.similarity(func.lower(Product.name), query.casefold()) * 2.0,
        func.ts_rank_cd(ts_document, ts_queries[0]) * 1.5,
        case((Product.name.ilike(query), 5.0), else_=0.0),
        case((Product.name.ilike(f"{query}%"), 2.0), else_=0.0),
    )
    return or_(fts_match, pattern_match, fuzzy), score


async def query_products(
    session: AsyncSession,
    *,
    query: str | None,
    category_id: uuid.UUID | None,
    subcategory_id: uuid.UUID | None,
    min_price: Decimal | None,
    max_price: Decimal | None,
    min_rating: int | None,
    availability: str | None,
    discounted: bool | None,
    sort: str,
    attributes: dict[str, str],
    offset: int,
    limit: int,
    include_unpublished: bool = False,
) -> tuple[list[ProductResponse], int, dict[str, Any]]:
    normalized = normalize_query(query)
    synonym_values = await synonym_terms(session, normalized)
    is_postgres = session.bind is not None and session.bind.dialect.name == "postgresql"
    if is_postgres:
        search_condition, rank = catalog_query(normalized, synonym_values)
    elif normalized:
        search_condition = or_(
            Product.name.ilike(f"%{normalized}%"), Product.description.ilike(f"%{normalized}%"),
            Product.sku.ilike(f"%{normalized}%"), cast(Product.tags, Text).ilike(f"%{normalized}%"),
            cast(Product.attributes, Text).ilike(f"%{normalized}%"), Category.name.ilike(f"%{normalized}%"),
        )
        rank = case((Product.name.ilike(normalized), 5.0), (Product.name.ilike(f"{normalized}%"), 2.0), else_=0.0)
    else:
        search_condition, rank = None, 0
    conditions = []
    if not include_unpublished:
        conditions.extend([Product.is_active.is_(True), Product.is_published.is_(True)])
    if search_condition is not None:
        conditions.append(search_condition)
    if category_id:
        children = select(Category.id).where(Category.parent_id == category_id)
        conditions.append(or_(Product.category_id == category_id, Product.category_id.in_(children)))
    if subcategory_id:
        conditions.append(Product.category_id == subcategory_id)
    if min_price is not None:
        conditions.append(Product.price >= min_price)
    if max_price is not None:
        conditions.append(Product.price <= max_price)
    availability_condition = None
    if availability == "in_stock":
        availability_condition = Product.stock_quantity > 0
        conditions.append(availability_condition)
    elif availability == "out_of_stock":
        availability_condition = Product.stock_quantity <= 0
        conditions.append(availability_condition)
    discount_condition = None
    if discounted is True:
        discount_condition = Product.compare_at_price > Product.price
        conditions.append(discount_condition)
    elif discounted is False:
        discount_condition = or_(Product.compare_at_price.is_(None), Product.compare_at_price <= Product.price)
        conditions.append(discount_condition)
    for key, value in attributes.items():
        conditions.append(cast(Product.attributes, Text).ilike(f'%"{key}": "{value}"%'))

    ratings = (
        select(Review.product_id.label("product_id"), func.avg(Review.rating).label("avg_rating"), func.count().label("review_count"))
        .where(Review.status == "published")
        .group_by(Review.product_id)
        .subquery()
    )
    promoted = select(SearchPromotion.product_id.label("product_id"), SearchPromotion.active.label("active")).where(SearchPromotion.active.is_(True)).subquery()
    rating_condition = func.coalesce(ratings.c.avg_rating, 0) >= min_rating if min_rating is not None else None
    if rating_condition is not None:
        conditions.append(rating_condition)
    popularity = (
        select(ProductInteraction.product_id.label("product_id"), func.count().label("activity"))
        .where(ProductInteraction.event_type.in_(["view", "click"]), ProductInteraction.created_at >= func.now() - timedelta(days=90))
        .group_by(ProductInteraction.product_id)
        .subquery()
    )
    base = select(Product.id).join(Category, Product.category_id == Category.id, isouter=True).where(*conditions)
    if rating_condition is not None:
        base = base.join(ratings, ratings.c.product_id == Product.id, isouter=True)
    total = int(await session.scalar(select(func.count()).select_from(base.subquery())) or 0)

    categories_query = (
        select(Category.id, Category.name, Category.parent_id, func.count(Product.id))
        .join(Product, Product.category_id == Category.id)
        .where(*conditions)
        .group_by(Category.id, Category.name, Category.parent_id)
        .order_by(Category.name)
    )
    if rating_condition is not None:
        categories_query = categories_query.join(ratings, ratings.c.product_id == Product.id, isouter=True)
    category_facets = [
        {"id": str(row[0]), "name": row[1], "parent_id": str(row[2]) if row[2] else None, "count": int(row[3])}
        for row in (await session.execute(categories_query)).all()
    ]
    facet_conditions = [condition for condition in conditions if condition is not rating_condition and condition is not availability_condition and condition is not discount_condition]
    aggregates = (await session.execute(
        select(
            func.count().filter(Product.stock_quantity > 0).label("in_stock"),
            func.count().filter(Product.stock_quantity <= 0).label("out_of_stock"),
            func.count().filter(Product.compare_at_price > Product.price).label("discounted"),
            func.min(Product.price).label("minimum"),
            func.max(Product.price).label("maximum"),
            *(func.count().filter(ratings.c.avg_rating >= star, ratings.c.avg_rating < star + 1)
              for star in range(1, 6)),
        ).select_from(Product)
        .join(ratings, ratings.c.product_id == Product.id, isouter=True)
        .join(Category, Product.category_id == Category.id, isouter=True)
        .where(*facet_conditions)
    )).one()

    order_by: list[Any]
    if sort == "price_asc":
        order_by = [Product.price.asc(), Product.id]
    elif sort == "price_desc":
        order_by = [Product.price.desc(), Product.id]
    elif sort == "newest":
        order_by = [Product.created_at.desc(), Product.id]
    elif sort == "popularity":
        order_by = [func.coalesce(popularity.c.activity, 0).desc(), Product.id]
    elif sort == "rating":
        order_by = [func.coalesce(ratings.c.avg_rating, 0).desc(), func.coalesce(ratings.c.review_count, 0).desc(), Product.id]
    else:
        order_by = [(rank + case((promoted.c.active.is_(True), 2.0), else_=0.0)).desc(), Product.created_at.desc(), Product.id] if normalized else [Product.created_at.desc(), Product.id]
    query_stmt = (
        select(Product, func.coalesce(ratings.c.avg_rating, 0), func.coalesce(ratings.c.review_count, 0))
        .join(Category, Product.category_id == Category.id, isouter=True)
        .join(ratings, ratings.c.product_id == Product.id, isouter=True)
        .where(*conditions)
        .order_by(*order_by)
        .offset(offset)
        .limit(limit)
    )
    if sort == "popularity":
        query_stmt = query_stmt.join(popularity, popularity.c.product_id == Product.id, isouter=True)
    if sort == "relevance" and normalized:
        query_stmt = query_stmt.join(promoted, promoted.c.product_id == Product.id, isouter=True)
    products = [
        ProductResponse.model_validate(product).model_copy(
            update={"rating_average": float(average), "rating_count": count},
        )
        for product, average, count in (await session.execute(query_stmt)).all()
    ]
    facets = {
        "categories": category_facets,
        "ratings": [{"rating": star, "count": count} for star, count in enumerate(aggregates[5:], 1)],
        "availability": {"in_stock": aggregates.in_stock, "out_of_stock": aggregates.out_of_stock},
        "discounted": aggregates.discounted,
        "price": {"minimum": str(aggregates.minimum) if aggregates.minimum is not None else None,
                  "maximum": str(aggregates.maximum) if aggregates.maximum is not None else None},
    }
    return products, total, facets


async def record_search(session: AsyncSession, query: str, result_count: int, user_id: uuid.UUID | None = None) -> None:
    normalized = normalize_query(query).casefold()
    if normalized:
        session.add(SearchEvent(normalized_query=normalized, event_type="search", result_count=result_count, user_id=user_id))
        await session.flush()
