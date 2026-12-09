import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.dependencies import AdminUser, CatalogServiceDep, InternalService
from app.models import Category, Product, SearchEvent, SearchPromotion, SearchSynonym
from app.search import normalize_query

router = APIRouter(prefix="/search", tags=["Search"])
admin_router = APIRouter(prefix="/admin/search", tags=["Search Administration"])
internal_router = APIRouter(prefix="/internal/search", tags=["Internal Search Events"])
logger = logging.getLogger(__name__)


async def enforce_rate_limit(request: Request) -> None:
    cache = getattr(request.app.state, "recommendation_cache", None)
    if cache is None:
        return
    minute = int(__import__("time").time() // 60)
    key = f"product-search:rate:{request.client.host if request.client else 'unknown'}:{minute}"
    try:
        count = await cache.eval("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],65) end; return n", 1, key)
        if count > 90:
            raise HTTPException(status_code=429, detail="Too many searches. Please wait a moment and try again.", headers={"Retry-After": "60"})
    except HTTPException:
        raise
    except Exception:
        # Search remains available during a Redis outage; the bounded query and DB remain protected.
        return


class SearchClick(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    product_id: uuid.UUID


class SearchConversion(SearchClick):
    order_id: uuid.UUID


class SynonymInput(BaseModel):
    term: str = Field(min_length=1, max_length=120)
    synonyms: list[str] = Field(min_length=1, max_length=20)


@router.get("/suggestions")
async def suggestions(
    request: Request, service: CatalogServiceDep,
    q: Annotated[str, Query(min_length=1, max_length=120)],
) -> dict:
    await enforce_rate_limit(request)
    value = normalize_query(q)
    cache = getattr(request.app.state, "recommendation_cache", None)
    cache_key = f"product-search:suggest:{value.casefold()}"
    if cache is not None:
        try:
            cached = await cache.get(cache_key)
            if cached:
                return json.loads(cached)
        except (RedisError, json.JSONDecodeError):
            logger.debug("Search suggestions cache could not be read.")
    session = service.session
    pattern = f"%{value}%"
    matches = or_(
        Product.name.ilike(pattern), Product.description.ilike(pattern), Product.sku.ilike(pattern),
        cast(Product.tags, Text).ilike(pattern), cast(Product.attributes, Text).ilike(pattern),
        Category.name.ilike(pattern), Category.description.ilike(pattern),
    )
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        matches = or_(matches, Product.name.op("%") (value))
    rows = (await session.execute(
        select(Product.id, Product.name, Product.price, Product.image_urls)
        .join(Category, Product.category_id == Category.id, isouter=True)
        .where(Product.is_active.is_(True), Product.is_published.is_(True), matches)
        .order_by(Product.name.asc()).limit(6)
    )).all()
    trending_rows = (await session.execute(
        select(SearchEvent.normalized_query, func.count().label("searches"))
        .where(SearchEvent.event_type == "search", SearchEvent.created_at >= func.now() - __import__("datetime").timedelta(days=30), SearchEvent.result_count > 0)
        .group_by(SearchEvent.normalized_query).order_by(func.count().desc()).limit(5)
    )).all()
    result = {
        "products": [{"id": str(row.id), "name": row.name, "price": str(row.price), "image_url": (row.image_urls or [None])[0]} for row in rows],
        "trending": [{"query": row.normalized_query, "count": row.searches} for row in trending_rows],
    }
    if cache is not None:
        try:
            await cache.set(cache_key, json.dumps(result), ex=60)
        except RedisError:
            logger.debug("Search suggestions cache could not be updated.")
    return result


@router.post("/click", status_code=204)
async def record_click(
    payload: SearchClick, service: CatalogServiceDep, request: Request,
) -> None:
    await enforce_rate_limit(request)
    query = normalize_query(payload.query).casefold()
    if not query:
        raise HTTPException(status_code=422, detail="Search query is required.")
    product = await service.repository.get_product(payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    service.session.add(SearchEvent(normalized_query=query, event_type="click", product_id=product.id))
    await service.session.flush()


@internal_router.post("/conversion", status_code=204)
async def record_conversion(payload: SearchConversion, service: CatalogServiceDep, _internal: InternalService) -> None:
    # Only trusted internal order/payment flows can record an attributed conversion.
    query = normalize_query(payload.query).casefold()
    if not query:
        raise HTTPException(status_code=422, detail="Search query is required.")
    await service.session.execute(
        pg_insert(SearchEvent).values(
            id=uuid.uuid4(), normalized_query=query, event_type="conversion",
            product_id=payload.product_id, order_id=payload.order_id,
        ).on_conflict_do_nothing(index_elements=["order_id"])
    )
    await service.session.flush()


@admin_router.get("/analytics")
async def search_analytics(service: CatalogServiceDep, _admin: AdminUser) -> dict:
    session = service.session
    window = SearchEvent.created_at >= func.now() - __import__("datetime").timedelta(days=30)
    totals = (await session.execute(
        select(SearchEvent.event_type, func.count()).where(window).group_by(SearchEvent.event_type)
    )).all()
    total_by_type = {row[0]: int(row[1]) for row in totals}
    popular = (await session.execute(
        select(SearchEvent.normalized_query, func.count().filter(SearchEvent.event_type == "search").label("impressions"),
               func.count().filter(SearchEvent.event_type == "click").label("clicks"),
               func.count().filter(SearchEvent.event_type == "conversion").label("conversions"))
        .where(window, SearchEvent.event_type.in_(["search", "click", "conversion"]))
        .group_by(SearchEvent.normalized_query).order_by(func.count().filter(SearchEvent.event_type == "search").desc()).limit(50)
    )).all()
    zero = (await session.execute(
        select(SearchEvent.normalized_query, func.count().label("searches"))
        .where(window, SearchEvent.event_type == "search", SearchEvent.result_count == 0)
        .group_by(SearchEvent.normalized_query).order_by(func.count().desc()).limit(50)
    )).all()
    count = total_by_type.get("search", 0)
    return {
        "period_days": 30,
        "impressions": count,
        "clicks": total_by_type.get("click", 0),
        "conversions": total_by_type.get("conversion", 0),
        "conversion_attribution_available": total_by_type.get("conversion", 0) > 0,
        "popular": [{"query": row[0], "impressions": row[1], "clicks": row[2], "conversions": row[3], "conversion_rate": (row[3] / row[1]) if row[1] else 0} for row in popular],
        "no_results": [{"query": row[0], "searches": row[1]} for row in zero],
    }


@admin_router.get("/synonyms")
async def list_synonyms(service: CatalogServiceDep, _admin: AdminUser) -> list[dict]:
    rows = (await service.session.scalars(select(SearchSynonym).order_by(SearchSynonym.term))).all()
    return [{"term": row.term, "synonyms": row.synonyms} for row in rows]


@admin_router.put("/synonyms")
async def save_synonym(payload: SynonymInput, service: CatalogServiceDep, _admin: AdminUser) -> dict:
    term = " ".join(payload.term.split()).casefold()
    normalized = list(dict.fromkeys(" ".join(item.split()).casefold() for item in payload.synonyms if item.strip()))
    if not term or not normalized or any(len(item) > 120 for item in normalized):
        raise HTTPException(status_code=422, detail="Enter a term and at least one valid synonym.")
    await service.session.execute(
        pg_insert(SearchSynonym).values(id=uuid.uuid4(), term=term, synonyms=normalized)
        .on_conflict_do_update(index_elements=["term"], set_={"synonyms": normalized, "updated_at": func.now()})
    )
    await service.session.flush()
    return {"term": term, "synonyms": normalized}


@admin_router.delete("/synonyms/{term}", status_code=204)
async def delete_synonym(term: str, service: CatalogServiceDep, _admin: AdminUser) -> None:
    row = await service.session.scalar(select(SearchSynonym).where(SearchSynonym.term == term.casefold()))
    if row is not None:
        await service.session.delete(row)


@admin_router.put("/promotions/{product_id}", status_code=204)
async def promote_product(product_id: uuid.UUID, service: CatalogServiceDep, _admin: AdminUser) -> None:
    if await service.repository.get_product(product_id) is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    await service.session.execute(
        pg_insert(SearchPromotion).values(product_id=product_id, active=True)
        .on_conflict_do_update(index_elements=["product_id"], set_={"active": True})
    )
    await service.session.flush()


@admin_router.get("/promotions")
async def list_promotions(service: CatalogServiceDep, _admin: AdminUser) -> list[dict]:
    rows = (await service.session.execute(
        select(Product.id, Product.name, Product.price, SearchPromotion.created_at)
        .join(SearchPromotion, SearchPromotion.product_id == Product.id)
        .where(SearchPromotion.active.is_(True))
        .order_by(SearchPromotion.created_at.desc())
        .limit(100)
    )).all()
    return [{"id": str(row.id), "name": row.name, "price": str(row.price), "created_at": row.created_at.isoformat()} for row in rows]


@admin_router.delete("/promotions/{product_id}", status_code=204)
async def unpromote_product(product_id: uuid.UUID, service: CatalogServiceDep, _admin: AdminUser) -> None:
    row = await service.session.get(SearchPromotion, product_id)
    if row is not None:
        await service.session.delete(row)
