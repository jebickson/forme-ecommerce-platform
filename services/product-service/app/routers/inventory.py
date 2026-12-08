import csv
import io
import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import AdminUser, InternalService
from app.inventory_movements import record_stock_movement
from app.models import InventoryMovement, InventoryReservation, Product
from app.search import invalidate_search_suggestions
from app.schemas import (
    InventoryCommitResponse,
    InventoryReleaseRequest,
    InventoryReservationRequest,
    InventoryReservationResponse,
)
from app.services.inventory import InventoryService

router = APIRouter(prefix="/internal/inventory", tags=["Internal Inventory"])
admin_router = APIRouter(prefix="/admin/inventory", tags=["Inventory Administration"])
Session = Annotated[AsyncSession, Depends(get_db)]
StockStatus = Literal["in_stock", "low_stock", "out_of_stock"]
InventorySort = Literal["name", "stock_asc", "stock_desc", "fast_selling", "slow_selling"]


class StockAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delta: int = Field(strict=True, ge=-2_147_483_647, le=2_147_483_647)
    reason: str = Field(max_length=300)
    request_id: UUID
    expected_stock_quantity: int | None = Field(default=None, strict=True, ge=0, le=2_147_483_647)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, reason: str) -> str:
        reason = reason.strip()
        if len(reason) < 4:
            raise ValueError("Enter an adjustment reason of at least 4 characters.")
        return reason

    @field_validator("delta")
    @classmethod
    def nonzero_delta(cls, delta: int) -> int:
        if delta == 0:
            raise ValueError("The adjustment quantity must be nonzero.")
        return delta


class ThresholdUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    low_stock_threshold: int = Field(strict=True, ge=0, le=2_147_483_647)


def _stock_details(product: Product) -> dict:
    return {
        "id": product.id,
        "name": product.name,
        "sku": product.sku,
        "stock_quantity": product.stock_quantity,
        "low_stock_threshold": product.low_stock_threshold,
        "is_active": product.is_active,
        "is_published": product.is_published,
    }


def _inventory_filters(term: str | None, stock_status: StockStatus | None) -> list:
    filters = []
    if term and (term := term.strip()):
        filters.append(or_(Product.name.icontains(term, autoescape=True), Product.sku.icontains(term, autoescape=True)))
    if stock_status == "out_of_stock":
        filters.append(Product.stock_quantity == 0)
    elif stock_status == "low_stock":
        filters.extend((Product.stock_quantity > 0, Product.stock_quantity <= Product.low_stock_threshold))
    elif stock_status == "in_stock":
        filters.append(Product.stock_quantity > Product.low_stock_threshold)
    return filters


def _inventory_query(filters, sort: InventorySort, days: int):
    cutoff = datetime.now(UTC) - timedelta(days=days)
    sold = (
        select(
            InventoryReservation.product_id,
            func.sum(InventoryReservation.quantity - func.coalesce(InventoryReservation.returned_quantity, 0)).label("units"),
        )
        .where(InventoryReservation.status == "committed",
               func.coalesce(InventoryReservation.committed_at, InventoryReservation.created_at) >= cutoff)
        .group_by(InventoryReservation.product_id)
        .subquery()
    )
    units = func.coalesce(sold.c.units, 0)
    primary_order = {
        "name": Product.name.asc(),
        "stock_asc": Product.stock_quantity.asc(),
        "stock_desc": Product.stock_quantity.desc(),
        "fast_selling": units.desc(),
        "slow_selling": units.asc(),
    }[sort]
    return (
        select(Product, units).outerjoin(sold, sold.c.product_id == Product.id)
        .where(*filters).order_by(primary_order, Product.name, Product.id)
    )


def _with_sales(product: Product, units: int, days: int) -> dict:
    rate = units / days
    # Cover fourteen days at the observed pace and respect the configured threshold.
    target = max(product.low_stock_threshold, math.ceil(rate * 14))
    return {
        **_stock_details(product),
        "units_sold": units,
        "daily_sales_rate": round(rate, 3),
        "days_until_depletion": round(product.stock_quantity / rate, 1) if rate else None,
        "recommended_restock_quantity": max(0, target - product.stock_quantity),
    }


@admin_router.get("")
async def list_inventory(
    session: Session,
    _admin: AdminUser,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: StockStatus | None = None,
    sort: InventorySort = "name",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> dict:
    filters = _inventory_filters(q, status)
    total = await session.scalar(select(func.count()).select_from(Product).where(*filters))
    rows = await session.execute(_inventory_query(filters, sort, days).offset(offset).limit(limit))
    return {
        "items": [_with_sales(product, units, days) for product, units in rows],
        "total": total or 0,
        "offset": offset,
        "limit": limit,
    }


def _spreadsheet_cell(value):
    # Neutralize formulas in administrator-entered product text.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@admin_router.get("/export")
async def export_inventory(
    session: Session,
    _admin: AdminUser,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: StockStatus | None = None,
    sort: InventorySort = "name",
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> Response:
    rows = await session.stream(_inventory_query(_inventory_filters(q, status), sort, days).execution_options(yield_per=250))
    output = io.StringIO(newline="")
    columns = ["id", "sku", "name", "stock_quantity", "low_stock_threshold", "is_active", "is_published",
               "units_sold", "daily_sales_rate", "days_until_depletion", "recommended_restock_quantity"]
    writer = csv.writer(output)
    writer.writerow([*columns, "sales_window_days"])
    async for product, units in rows:
        item = _with_sales(product, units, days)
        writer.writerow([*(_spreadsheet_cell(item[column]) for column in columns), days])
    return Response(output.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="inventory-report.csv"',
        "Cache-Control": "no-store",
    })


@admin_router.get("/{product_id}/movements")
async def inventory_movements(
    product_id: UUID,
    session: Session,
    _admin: AdminUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    condition = InventoryMovement.product_id == product_id
    total = await session.scalar(select(func.count()).select_from(InventoryMovement).where(condition))
    if not total and await session.get(Product, product_id) is None:
        raise HTTPException(404, "Product not found.")
    rows = await session.scalars(
        select(InventoryMovement).where(condition)
        .order_by(InventoryMovement.created_at.desc(), InventoryMovement.id.desc()).offset(offset).limit(limit)
    )
    fields = ("id", "product_id", "kind", "delta", "quantity", "quantity_before", "quantity_after",
              "reason", "actor_id", "reservation_id", "created_at")
    return {"items": [{field: getattr(row, field) for field in fields} for row in rows],
            "total": total or 0, "offset": offset, "limit": limit}


async def _locked_product(session: AsyncSession, product_id: UUID) -> Product:
    product = await session.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(404, "Product not found.")
    return product


@admin_router.post("/{product_id}/adjust")
async def adjust_inventory(
    product_id: UUID,
    adjustment: StockAdjustment,
    request: Request,
    session: Session,
    admin: AdminUser,
) -> dict:
    product = await _locked_product(session, product_id)
    previous = await session.scalar(
        select(InventoryMovement).where(
            InventoryMovement.product_id == product_id, InventoryMovement.request_id == adjustment.request_id,
        )
    )
    if previous is not None:
        if previous.kind != "adjusted" or previous.actor_id != admin or previous.delta != adjustment.delta or previous.reason != adjustment.reason:
            raise HTTPException(409, "This request ID already belongs to a different adjustment.")
        return _stock_details(product)
    before = product.stock_quantity
    if adjustment.expected_stock_quantity is not None and adjustment.expected_stock_quantity != before:
        raise HTTPException(409, "Stock changed. Refresh before adjusting it.")
    after = before + adjustment.delta
    held = await session.scalar(
        select(func.coalesce(func.sum(InventoryReservation.quantity), 0)).where(
            InventoryReservation.product_id == product_id, InventoryReservation.status == "reserved",
        )
    )
    if after < 0 or after + held > 2_147_483_647:
        raise HTTPException(409, "The adjustment is outside the allowed stock range.")
    product.stock_quantity = after
    await record_stock_movement(session, product, before, "adjusted", adjustment.reason,
                                actor_id=admin, request_id=adjustment.request_id)
    await session.commit()
    await invalidate_search_suggestions(getattr(request.app.state, "recommendation_cache", None))
    return _stock_details(product)


@admin_router.patch("/{product_id}/threshold")
async def update_threshold(
    product_id: UUID,
    update: ThresholdUpdate,
    session: Session,
    admin: AdminUser,
) -> dict:
    product = await _locked_product(session, product_id)
    previous = product.low_stock_threshold
    if previous != update.low_stock_threshold:
        product.low_stock_threshold = update.low_stock_threshold
        await record_stock_movement(session, product, product.stock_quantity, "threshold",
                                    f"Low-stock threshold changed from {previous} to {product.low_stock_threshold}",
                                    actor_id=admin, previous_threshold=previous)
    return _stock_details(product)


class ReturnedItem(BaseModel):
    product_id: UUID
    quantity: int = Field(strict=True, ge=1)


class ReturnRestock(BaseModel):
    case_id: UUID
    items: list[ReturnedItem] = Field(min_length=1, max_length=100)


@router.post("/reservations/{reservation_id}/return")
async def restock_return(
    reservation_id: UUID, request: ReturnRestock,
    session: Annotated[AsyncSession, Depends(get_db)], _service: InternalService,
) -> dict:
    await InventoryService(session).restock_return(reservation_id, request.case_id, request.items)
    return {"status": "restocked"}


@router.post(
    "/reservations",
    response_model=InventoryReservationResponse,
    summary="Atomically reserve product inventory",
)
async def reserve_inventory(
    request: InventoryReservationRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    _service: InternalService,
) -> InventoryReservationResponse:
    result, expires_at = await InventoryService(session).reserve(request)
    return InventoryReservationResponse(
        reservation_id=request.reservation_id,
        status=result,
        expires_at=expires_at,
    )


@router.post(
    "/reservations/{reservation_id}/release",
    response_model=InventoryReservationResponse,
    summary="Release a reservation and restore available inventory",
)
async def release_inventory(
    reservation_id: UUID,
    request: InventoryReleaseRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    _service: InternalService,
) -> InventoryReservationResponse:
    result, expires_at, released_items = await InventoryService(session).release(
        reservation_id,
        request.reason,
    )
    return InventoryReservationResponse(
        reservation_id=reservation_id,
        status=result,
        expires_at=expires_at,
        released_items=released_items,
    )


@router.post(
    "/reservations/{reservation_id}/commit",
    response_model=InventoryCommitResponse,
    summary="Commit reserved inventory after verified payment",
)
async def commit_inventory(
    reservation_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    _service: InternalService,
) -> InventoryCommitResponse:
    result = await InventoryService(session).commit(reservation_id)
    return InventoryCommitResponse(reservation_id=reservation_id, status=result)
