from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import AuthenticatedUser
from app.models import Product
from app.stock_alerts import StockSubscription

router = APIRouter(prefix="/inventory/subscriptions", tags=["Stock subscriptions"])
Database = Annotated[AsyncSession, Depends(get_db)]


@router.get("/{product_id}")
async def subscription_status(product_id: UUID, user_id: AuthenticatedUser, db: Database) -> dict[str, bool]:
    row = await db.get(StockSubscription, (product_id, user_id))
    return {"subscribed": row is not None and row.inactive_at is None}


@router.post("/{product_id}")
async def subscribe(product_id: UUID, user_id: AuthenticatedUser, db: Database) -> dict[str, bool]:
    async with db.begin():
        product = await db.scalar(select(Product).where(Product.id == product_id).with_for_update())
        if not product or not product.is_active or not product.is_published:
            raise HTTPException(404, "Product not found.")
        if product.stock_quantity > 0:
            raise HTTPException(409, "This product is back in stock.")
        row = await db.get(StockSubscription, (product_id, user_id))
        now = datetime.now(UTC)
        if row is None:
            db.add(StockSubscription(product_id=product_id, user_id=user_id, subscribed_at=now))
        elif row.inactive_at is not None:
            row.inactive_at = None
            row.subscribed_at = now
    return {"subscribed": True}


@router.delete("/{product_id}")
async def unsubscribe(product_id: UUID, user_id: AuthenticatedUser, db: Database) -> dict[str, bool]:
    async with db.begin():
        await db.scalar(select(Product.id).where(Product.id == product_id).with_for_update())
        row = await db.get(StockSubscription, (product_id, user_id))
        if row and row.inactive_at is None:
            row.inactive_at = datetime.now(UTC)
    return {"subscribed": False}
