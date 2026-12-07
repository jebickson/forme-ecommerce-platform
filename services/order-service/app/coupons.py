from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import DownstreamError, InventoryRejected, OrderClients
from app.database import get_db
from app.dependencies import AccessToken, AdminUserId, UserId, get_order_clients
from app.models import Coupon, Order

router = APIRouter(tags=["Coupons"])
DB = Annotated[AsyncSession, Depends(get_db)]
Clients = Annotated[OrderClients, Depends(get_order_clients)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$")]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]

# Pending orders reserve a use; captured orders retain it even after refunds.
IN_USE = or_(
    Order.status.in_(("reservation_pending", "pending_payment", "cancellation_pending", "expiry_pending", "paid")),
    Order.payment_reference.is_not(None),
)


class QuoteRequest(BaseModel):
    code: Code


class CouponInput(BaseModel):
    code: Code
    kind: Literal["percent", "fixed"]
    value: Money
    minimum: Money = Decimal(0)
    maximum_discount: Money | None = None
    expires_at: datetime | None = None
    first_order: bool = False
    customer_limit: int = Field(default=1, ge=1, le=1000000)
    usage_limit: int | None = Field(default=None, ge=1, le=1000000)
    active: bool = True


async def lock_checkout(db: AsyncSession, user: UUID) -> None:
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(select(func.pg_advisory_xact_lock(int.from_bytes(user.bytes[:8], "big", signed=True))))


async def evaluate(db: AsyncSession, user: UUID, code: str, subtotal: Decimal, reserve=False):
    query = select(Coupon).where(Coupon.code == code)
    coupon = await db.scalar(query.with_for_update() if reserve else query)
    if coupon is None or not coupon.active:
        raise HTTPException(409, "This coupon is invalid or inactive.")
    if coupon.expires_at and coupon.expires_at.replace(tzinfo=coupon.expires_at.tzinfo or UTC) <= datetime.now(UTC):
        raise HTTPException(409, "This coupon has expired.")
    if subtotal < coupon.minimum:
        raise HTTPException(409, f"This coupon requires a subtotal of at least ₹{coupon.minimum:.2f}.")
    if coupon.first_order and await db.scalar(select(Order.id).where(Order.user_id == user, IN_USE).limit(1)):
        raise HTTPException(409, "This coupon is valid only on your first order. Finish or cancel any pending order first.")
    uses = select(func.count()).select_from(Order).where(Order.coupon_id == coupon.id, IN_USE)
    if coupon.usage_limit is not None and await db.scalar(uses) >= coupon.usage_limit:
        raise HTTPException(409, "This coupon has reached its usage limit.")
    if await db.scalar(uses.where(Order.user_id == user)) >= coupon.customer_limit:
        raise HTTPException(409, "You have reached your usage limit for this coupon.")
    discount = subtotal * coupon.value / 100 if coupon.kind == "percent" else coupon.value
    if coupon.maximum_discount is not None:
        discount = min(discount, coupon.maximum_discount)
    # Preserve a positive payable balance for the existing payment flow.
    discount = min(discount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), subtotal - Decimal("1.00"))
    if discount <= 0:
        raise HTTPException(409, "This coupon cannot be applied to this cart.")
    return coupon, discount


@router.post("/coupons/quote")
async def quote(data: QuoteRequest, db: DB, user: UserId, token: AccessToken, clients: Clients):
    try:
        cart = await clients.cart.get_cart(token)
    except DownstreamError as error:
        raise HTTPException(error.status_code, str(error)) from error
    if not cart.items or any(not line.is_available for line in cart.items):
        raise HTTPException(409, "Your cart is empty or includes unavailable quantities.")
    subtotal = Decimal(0)
    for line in cart.items:
        try:
            product = await clients.products.get_product(line.product.id)
        except InventoryRejected as error:
            raise HTTPException(409, str(error)) from error
        except DownstreamError as error:
            raise HTTPException(503, str(error)) from error
        if line.quantity > product.stock_quantity:
            raise HTTPException(409, f"Only {product.stock_quantity} of {product.name} remain.")
        subtotal += product.price * line.quantity
    coupon, discount = await evaluate(db, user, data.code, subtotal)
    return {"code": coupon.code, "subtotal": str(subtotal), "discount": str(discount), "payable": str(subtotal - discount)}


@router.get("/admin/coupons")
async def list_coupons(db: DB, admin: AdminUserId, q: Annotated[str, Query(max_length=32)] = "",
                       status: Literal["active", "disabled", "expired", "exhausted"] | None = None,
                       offset: Annotated[int, Query(ge=0)] = 0):
    usage = select(func.count()).select_from(Order).where(Order.coupon_id == Coupon.id, IN_USE).correlate(Coupon).scalar_subquery()
    captured = select(func.count()).select_from(Order).where(
        Order.coupon_id == Coupon.id, or_(Order.status == "paid", Order.payment_reference.is_not(None)),
    ).correlate(Coupon).scalar_subquery()
    query = select(Coupon, usage, captured)
    if q.strip():
        query = query.where(Coupon.code.contains(q.strip().upper(), autoescape=True))
    now = datetime.now(UTC)
    available = or_(Coupon.expires_at.is_(None), Coupon.expires_at > now)
    if status == "active":
        query = query.where(Coupon.active, available, or_(Coupon.usage_limit.is_(None), usage < Coupon.usage_limit))
    elif status == "disabled":
        query = query.where(Coupon.active.is_(False))
    elif status == "expired":
        query = query.where(Coupon.active, Coupon.expires_at <= now)
    elif status == "exhausted":
        query = query.where(Coupon.active, available, usage >= Coupon.usage_limit)
    rows = (await db.execute(query.order_by(Coupon.code).offset(offset).limit(21))).all()
    items = []
    for coupon, uses, paid in rows[:20]:
        state = "active"
        if not coupon.active:
            state = "disabled"
        elif coupon.expires_at and coupon.expires_at.replace(tzinfo=coupon.expires_at.tzinfo or UTC) <= now:
            state = "expired"
        elif coupon.usage_limit is not None and uses >= coupon.usage_limit:
            state = "exhausted"
        items.append({**CouponInput.model_validate(coupon, from_attributes=True).model_dump(mode="json"),
                      "id": coupon.id, "usage": uses, "redeemed": paid, "status": state})
    return {"items": items, "more": len(rows) > 20}


@router.post("/admin/coupons", status_code=201)
@router.put("/admin/coupons/{coupon_id}")
async def save_coupon(data: CouponInput, db: DB, admin: AdminUserId, coupon_id: UUID | None = None):
    if data.value <= 0 or (data.kind == "percent" and data.value > 100) or data.maximum_discount == 0:
        raise HTTPException(422, "Enter a positive discount. Percentage discounts cannot exceed 100%.")
    if data.expires_at and data.expires_at.utcoffset() is None:
        raise HTTPException(422, "Include a time zone in the expiry date.")
    if coupon_id:
        coupon = await db.scalar(select(Coupon).where(Coupon.id == coupon_id).with_for_update())
        if coupon is None:
            raise HTTPException(404, "Coupon not found.")
        for key, value in data.model_dump().items():
            setattr(coupon, key, value)
    else:
        coupon = Coupon(**data.model_dump())
        db.add(coupon)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "This coupon code already exists.") from None
    return {"id": coupon.id}
