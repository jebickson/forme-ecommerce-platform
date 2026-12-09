"""Public catalog snapshots keyed by the committed PostgreSQL generation."""

from collections.abc import Awaitable, Callable
from hashlib import sha256
from typing import TypeVar

from fastapi import Request
from prometheus_client import Counter
from pydantic import TypeAdapter, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")
cache_requests = Counter("shop_catalog_cache_requests", "Public catalog cache outcomes", ("resource", "outcome"))


async def public_snapshot(
    request: Request,
    session: AsyncSession,
    resource: str,
    variant: str,
    schema: TypeAdapter[T],
    load: Callable[[], Awaitable[T]],
) -> T:
    redis = getattr(request.app.state, "recommendation_cache", None)
    if redis is None or session.get_bind().dialect.name != "postgresql":
        return await load()
    # Price and stock writes update this value inside the same DB transaction.
    revisions = (await session.execute(text(
        "SELECT revision FROM catalog_revisions "
        "WHERE source = 'categories' OR :with_products ORDER BY source"
    ), {"with_products": resource == "products"})).scalars().all()
    digest = sha256(variant.encode()).hexdigest()
    key = f"catalog:v1:{resource}:{':'.join(map(str, revisions))}:{digest}"
    try:
        cached = await redis.get(key)
        if cached is not None:
            value = schema.validate_json(cached)
            cache_requests.labels(resource, "hit").inc()
            return value
    except (RedisError, ValidationError):
        cache_requests.labels(resource, "fallback").inc()
        return await load()

    cache_requests.labels(resource, "miss").inc()
    value = await load()
    try:
        await redis.set(key, schema.dump_json(value), ex=60)
    except RedisError:
        cache_requests.labels(resource, "write_error").inc()
    return value
