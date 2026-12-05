from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ShipmentStatus = Literal[
    "Processing",
    "Packed",
    "Shipped",
    "Out for Delivery",
    "Delivered",
    "Cancelled",
]
AdminShipmentStatus = Literal[
    "Packed",
    "Shipped",
    "Out for Delivery",
    "Delivered",
    "Cancelled",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShippingAddressSnapshot(StrictModel):
    recipient_name: Annotated[str, Field(min_length=1, max_length=160)]
    phone: Annotated[str, Field(min_length=7, max_length=32)]
    address_line1: Annotated[str, Field(min_length=1, max_length=250)]
    address_line2: str | None = Field(default=None, max_length=250)
    city: Annotated[str, Field(min_length=1, max_length=120)]
    state: Annotated[str, Field(min_length=1, max_length=120)]
    postal_code: Annotated[str, Field(min_length=3, max_length=16)]
    country: Annotated[str, Field(min_length=1, max_length=100)]


class PaymentCompletedEvent(StrictModel):
    event_id: UUID
    event_type: Literal["payment.completed.v1"]
    order_id: UUID
    user_id: UUID
    order_number: Annotated[str, Field(min_length=1, max_length=32)]
    payment_id: Annotated[str, Field(min_length=1, max_length=64)]
    currency: Literal["INR"]
    subtotal: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    shipping_address: ShippingAddressSnapshot
    paid_at: datetime

    @field_validator("paid_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("paid_at must include a timezone.")
        return value


class ShipmentStatusEventResponse(BaseModel):
    status: ShipmentStatus
    note: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShipmentResponse(BaseModel):
    id: UUID
    order_id: UUID
    order_number: str
    tracking_number: str
    status: ShipmentStatus
    currency: Literal["INR"]
    subtotal: Decimal
    shipping_address: ShippingAddressSnapshot
    estimated_delivery_at: datetime
    status_history: list[ShipmentStatusEventResponse] = Field(
        validation_alias="status_events",
    )
    created_at: datetime
    updated_at: datetime


class ShipmentPage(BaseModel):
    items: list[ShipmentResponse]
    total: int
    offset: int
    limit: int


class ShipmentStatusUpdate(StrictModel):
    status: AdminShipmentStatus
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def trim_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("A status note cannot be blank.")
        return value
