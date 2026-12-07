from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import InternalService
from app.schemas import (
    InventoryCommitResponse,
    InventoryReleaseRequest,
    InventoryReservationRequest,
    InventoryReservationResponse,
)
from app.services.inventory import InventoryService

router = APIRouter(prefix="/internal/inventory", tags=["Internal Inventory"])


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
