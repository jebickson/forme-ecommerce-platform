from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EventType = Literal[
    "account.registered.v1",
    "order.confirmed.v1",
    "order.cancelled.v1",
    "payment.completed.v1",
    "payment.failed.v1",
    "shipment.created.v1",
    "shipment.status_changed.v1",
]


class DomainEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_id: UUID
    event_type: EventType
    user_id: UUID
    occurred_at: datetime | None = None
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    order_id: UUID | None = None
    order_number: str | None = None
    currency: Literal["INR"] | None = None
    subtotal: Annotated[str, Field(pattern=r"^\d{1,10}(\.\d{1,2})?$")] | None = None
    items: list[OrderItemSnapshot] = Field(default_factory=list)
    shipping_address: dict[str, object] | None = None
    payment_id: str | None = None
    amount_paise: int | None = Field(default=None, ge=0)
    failure_reason: Annotated[str, Field(max_length=500)] | None = None
    shipment_id: UUID | None = None
    tracking_number: str | None = None
    status: str | None = None
    estimated_delivery_at: datetime | None = None
    note: Annotated[str, Field(max_length=500)] | None = None


class OrderItemSnapshot(BaseModel):
    product_name: Annotated[str, Field(min_length=1, max_length=200)]
    quantity: Annotated[int, Field(ge=1)]
    unit_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    line_subtotal: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    image_url: str | None = None


class UserContact(BaseModel):
    email: str
    first_name: str
    last_name: str


class NotificationResponse(BaseModel):
    id: UUID
    event_type: EventType
    title: str
    message: str
    data: dict[str, object]
    read_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationPage(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
    offset: int
    limit: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class ReadAllResponse(BaseModel):
    updated_count: int
