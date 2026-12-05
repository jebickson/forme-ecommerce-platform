from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import UserId
from app.models import Order, ShippingAddress
from app.schemas import AddressCreate, AddressResponse, AddressUpdate

router = APIRouter(prefix="/addresses", tags=["Shipping Addresses"])


async def _apply_default(
    session: AsyncSession,
    user_id: UUID,
    selected_id: UUID | None,
) -> None:
    addresses = await session.scalars(
        select(ShippingAddress).where(ShippingAddress.user_id == user_id)
    )
    for address in addresses.all():
        address.is_default = address.id == selected_id


@router.get("", response_model=list[AddressResponse], summary="List saved addresses")
async def list_addresses(
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
) -> list[AddressResponse]:
    result = await session.scalars(
        select(ShippingAddress)
        .where(ShippingAddress.user_id == user_id)
        .order_by(ShippingAddress.is_default.desc(), ShippingAddress.created_at.desc())
    )
    return [AddressResponse.model_validate(address) for address in result.all()]


@router.post(
    "",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a shipping address",
)
async def create_address(
    request: AddressCreate,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
) -> AddressResponse:
    existing = await session.scalar(
        select(ShippingAddress.id).where(ShippingAddress.user_id == user_id).limit(1)
    )
    if request.is_default or existing is None:
        await _apply_default(session, user_id, None)
    values = request.model_dump()
    values["is_default"] = request.is_default or existing is None
    address = ShippingAddress(user_id=user_id, **values)
    session.add(address)
    await session.flush()
    return AddressResponse.model_validate(address)


@router.put(
    "/{address_id}",
    response_model=AddressResponse,
    summary="Update a saved shipping address",
)
async def update_address(
    address_id: UUID,
    request: AddressUpdate,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
) -> AddressResponse:
    address = await session.scalar(
        select(ShippingAddress).where(
            ShippingAddress.id == address_id,
            ShippingAddress.user_id == user_id,
        )
    )
    if address is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shipping address was not found.",
        )
    values = request.model_dump(exclude_unset=True)
    if values.get("is_default") is True:
        await _apply_default(session, user_id, None)
        address.is_default = True
    for field, value in values.items():
        if field != "is_default":
            setattr(address, field, value)
    address.updated_at = datetime.now(UTC)
    await session.flush()
    return AddressResponse.model_validate(address)


@router.delete(
    "/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved shipping address",
)
async def delete_address(
    address_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
) -> None:
    address = await session.scalar(
        select(ShippingAddress).where(
            ShippingAddress.id == address_id,
            ShippingAddress.user_id == user_id,
        )
    )
    if address is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shipping address was not found.",
        )
    referenced = await session.scalar(
        select(Order.id).where(Order.address_id == address.id).limit(1)
    )
    if referenced is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This address is retained for order history and cannot be deleted.",
        )
    was_default = address.is_default
    await session.delete(address)
    if was_default:
        replacement = await session.scalar(
            select(ShippingAddress)
            .where(
                ShippingAddress.user_id == user_id,
                ShippingAddress.id != address.id,
            )
            .order_by(ShippingAddress.created_at.desc())
            .limit(1)
        )
        if replacement is not None:
            replacement.is_default = True
