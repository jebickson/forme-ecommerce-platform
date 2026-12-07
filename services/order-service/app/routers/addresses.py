from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import UserId
from app.models import ShippingAddress
from app.schemas import AddressCreate, AddressResponse, AddressSnapshot, AddressUpdate

router = APIRouter(prefix="/addresses", tags=["Shipping Addresses"])

Database = Annotated[AsyncSession, Depends(get_db)]


async def _active_addresses(
    session: AsyncSession, user_id: UUID, *, for_update: bool = False,
) -> list[ShippingAddress]:
    if for_update and session.get_bind().dialect.name == "postgresql":
        # Serialize changes even when the customer has no saved addresses yet.
        lock_key = int.from_bytes(user_id.bytes[:8], byteorder="big", signed=True)
        await session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    result = await session.scalars(
        select(ShippingAddress)
        .where(
            ShippingAddress.user_id == user_id,
            ShippingAddress.deleted_at.is_(None),
        )
        .order_by(
            ShippingAddress.is_default.desc(),
            ShippingAddress.created_at.desc(),
            ShippingAddress.id.desc(),
        )
    )
    return list(result.all())


def _address_key(values: dict[str, object]) -> tuple[str, ...]:
    return tuple(
        "".join(char for char in str(values[field] or "") if char.isdigit())
        if field == "phone"
        else " ".join(str(values[field] or "").casefold().split())
        for field in AddressSnapshot.model_fields
    )


def _address_values(address: ShippingAddress) -> dict[str, object]:
    return {field: getattr(address, field) for field in AddressSnapshot.model_fields}


def _selected_address(
    addresses: list[ShippingAddress], address_id: UUID,
) -> ShippingAddress:
    for address in addresses:
        if address.id == address_id:
            return address
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Shipping address was not found.",
    )


def _set_default(addresses: list[ShippingAddress], selected: ShippingAddress) -> None:
    for address in addresses:
        address.is_default = address is selected


@router.get("", response_model=list[AddressResponse], summary="List saved addresses")
async def list_addresses(session: Database, user_id: UserId) -> list[AddressResponse]:
    return [
        AddressResponse.model_validate(address)
        for address in await _active_addresses(session, user_id)
    ]


@router.post(
    "",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": AddressResponse, "description": "Existing address reused"}},
    summary="Save a shipping address",
)
async def create_address(
    request: AddressCreate, response: Response, session: Database, user_id: UserId,
) -> AddressResponse:
    addresses = await _active_addresses(session, user_id, for_update=True)
    values = request.model_dump(exclude={"is_default"})
    key = _address_key(values)
    for address in addresses:
        if _address_key(_address_values(address)) == key:
            if request.is_default or not any(item.is_default for item in addresses):
                _set_default(addresses, address)
                await session.flush()
                await session.refresh(address)
            response.status_code = status.HTTP_200_OK
            return AddressResponse.model_validate(address)

    address = ShippingAddress(user_id=user_id, **values, is_default=False)
    session.add(address)
    if request.is_default or not any(item.is_default for item in addresses):
        _set_default([*addresses, address], address)
    await session.flush()
    return AddressResponse.model_validate(address)


@router.put(
    "/{address_id}",
    response_model=AddressResponse,
    summary="Update a saved shipping address",
)
async def update_address(
    address_id: UUID, request: AddressUpdate, session: Database, user_id: UserId,
) -> AddressResponse:
    addresses = await _active_addresses(session, user_id, for_update=True)
    address = _selected_address(addresses, address_id)
    changes = request.model_dump(exclude_unset=True, exclude={"is_default"})
    current = _address_values(address)
    key = _address_key(current | changes)
    if key != _address_key(current) and any(
        candidate is not address and _address_key(_address_values(candidate)) == key
        for candidate in addresses
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This shipping address is already saved. Select the existing address.",
        )
    for field, value in changes.items():
        setattr(address, field, value)
    if request.is_default or not any(item.is_default for item in addresses):
        _set_default(addresses, address)
    address.updated_at = datetime.now(UTC)
    await session.flush()
    return AddressResponse.model_validate(address)


@router.delete(
    "/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove an address from the address book",
)
async def delete_address(address_id: UUID, session: Database, user_id: UserId) -> None:
    addresses = await _active_addresses(session, user_id, for_update=True)
    address = _selected_address(addresses, address_id)
    address.deleted_at = datetime.now(UTC)
    address.is_default = False
    remaining = [item for item in addresses if item is not address]
    if remaining and not any(item.is_default for item in remaining):
        remaining[0].is_default = True
    await session.flush()
