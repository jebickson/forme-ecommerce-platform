from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

EventType = Literal[
    "review.approved.v1",
    "review.responded.v1",
    "account.registered.v1",
    "order.confirmed.v1",
    "order.cancelled.v1",
    "return.requested.v1",
    "return.approved.v1",
    "return.rejected.v1",
    "refund.initiated.v1",
    "refund.completed.v1",
    "refund.failed.v1",
    "payment.completed.v1",
    "payment.failed.v1",
    "invoice.generated.v1",
    "credit-note.generated.v1",
    "shipment.created.v1",
    "shipment.status_changed.v1",
    "support.ticket.created.v1",
    "support.ticket.reply.v1",
    "support.ticket.resolved.v1",
    "support.ticket.reopened.v1",
    "support.ticket.customer_reply.v1",
    "support.ticket.new.v1",
    "support.ticket.staff_reopened.v1",
    "support.ticket.assigned.v1",
    "support.ticket.urgent.v1",
    "support.ticket.closed.v1",
    "support.ticket.status_changed.v1",
    "inventory.product.back_in_stock.v1",
    "inventory.product.low_stock.v1",
    "inventory.product.out_of_stock.v1",
]

INVENTORY_ADMIN_EVENTS = frozenset({"inventory.product.low_stock.v1", "inventory.product.out_of_stock.v1"})
BACK_IN_STOCK_EVENT = "inventory.product.back_in_stock.v1"


class InventoryAdminEvent(BaseModel):
    event_id: UUID
    event_type: Literal["inventory.product.low_stock.v1", "inventory.product.out_of_stock.v1"]
    product_id: UUID
    product_name: Annotated[str, Field(min_length=1, max_length=200)]
    available_quantity: Annotated[int, Field(ge=0)]

STAFF_SUPPORT_EVENTS = frozenset({
    "support.ticket.customer_reply.v1", "support.ticket.new.v1",
    "support.ticket.staff_reopened.v1", "support.ticket.assigned.v1",
    "support.ticket.urgent.v1",
})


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
    coupon_code: Annotated[str, Field(max_length=32)] | None = None
    discount_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    product_id: UUID | None = None
    product_name: Annotated[str, Field(max_length=200)] | None = None
    available_quantity: Annotated[int, Field(ge=0)] | None = None
    order_number: str | None = None
    invoice_id: UUID | None = None
    invoice_number: str | None = None
    credit_note_id: UUID | None = None
    credit_note_number: str | None = None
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
    ticket_id: UUID | None = None
    ticket_reference: Annotated[str, Field(max_length=32)] | None = None
    ticket_subject: Annotated[str, Field(max_length=160)] | None = None
    support_staff: bool = False
    assigned_to: UUID | None = None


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

    @field_validator("title", "message", mode="before")
    @classmethod
    def display_current_brand(cls, value):
        return value.replace("Forme", "JebicksonShop") if isinstance(value, str) else value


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


class AdminEmailDeliveryResponse(BaseModel):
    id: UUID
    event_id: UUID
    user_id: UUID
    notification_id: UUID
    event_type: str
    title: str
    channel: str
    status: str
    retry_count: int
    provider_message_id: str | None
    error_details: str | None
    created_at: datetime
    sent_at: datetime | None


class AdminEmailDeliveryPage(BaseModel):
    items: list[AdminEmailDeliveryResponse]
    total: int
    offset: int
    limit: int
