from uuid import UUID
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.dependencies import Database, InternalService
from app.models import Order, OrderItem

router = APIRouter(prefix="/internal/recommendations", tags=["Internal Recommendations"])


@router.get("/customer/{user_id}")
async def customer_purchase_signals(
    user_id: UUID,
    _internal: InternalService,
    db: Database,
) -> dict[str, list[str]]:
    result = await db.scalars(
        select(OrderItem.product_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user_id, Order.status == "paid")
        .order_by(Order.created_at.desc())
        .limit(100)
    )
    return {"product_ids": [str(value) for value in result.all()]}


@router.get("/trending")
async def recently_purchased_products(
    _internal: InternalService,
    db: Database,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, list[dict[str, str | int]]]:
    since = datetime.now(UTC) - timedelta(days=30)
    rows = (await db.execute(
        select(OrderItem.product_id, func.sum(OrderItem.quantity).label("quantity"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status == "paid", Order.created_at >= since)
        .group_by(OrderItem.product_id)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(limit)
    )).all()
    return {"items": [{"product_id": str(row.product_id), "quantity": int(row.quantity)} for row in rows]}


@router.get("/product/{product_id}/frequently-bought-together")
async def frequently_bought_together(
    product_id: UUID,
    _internal: InternalService,
    db: Database,
    limit: int = Query(default=12, ge=1, le=30),
) -> dict[str, list[dict[str, str | int]]]:
    # Keep the co-occurrence query tied to paid orders and aggregate by distinct orders.
    source = OrderItem.__table__.alias("source_item")
    other = OrderItem.__table__.alias("other_item")
    statement = (
        select(other.c.product_id, func.count(func.distinct(source.c.order_id)).label("orders"))
        .select_from(source.join(other, source.c.order_id == other.c.order_id).join(Order, Order.id == source.c.order_id))
        .where(source.c.product_id == product_id, other.c.product_id != product_id, Order.status == "paid")
        .group_by(other.c.product_id)
        .order_by(func.count(func.distinct(source.c.order_id)).desc())
        .limit(limit)
    )
    rows = (await db.execute(statement)).all()
    return {"items": [{"product_id": str(row.product_id), "orders": int(row.orders)} for row in rows]}


class ConversionPair(BaseModel):
    user_id: UUID
    product_id: UUID
    clicked_at: datetime


class ConversionRequest(BaseModel):
    pairs: list[ConversionPair] = Field(max_length=500)


@router.post("/conversions")
async def recommendation_conversions(
    body: ConversionRequest,
    _internal: InternalService,
    db: Database,
) -> dict[str, int]:
    if not body.pairs:
        return {"conversions": 0}
    conditions = [
        (Order.user_id == pair.user_id) & (OrderItem.product_id == pair.product_id) & (Order.created_at >= pair.clicked_at)
        for pair in body.pairs
    ]
    matched = (
        select(Order.user_id, OrderItem.product_id)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.status == "paid", or_(*conditions))
        .distinct()
        .subquery()
    )
    count = await db.scalar(select(func.count()).select_from(matched))
    return {"conversions": int(count or 0)}
