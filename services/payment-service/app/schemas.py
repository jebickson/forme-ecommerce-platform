from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderPaymentSnapshot(BaseModel):
    id: UUID
    order_number: str
    status: str
    currency: Literal["INR"]
    subtotal: Decimal
    reservation_expires_at: datetime


class ShippingAddressSnapshot(BaseModel):
    recipient_name: str
    phone: str
    address_line1: str
    address_line2: str | None
    city: str
    state: str
    postal_code: str
    country: str


class PaymentCaptureConfirmation(BaseModel):
    order_id: UUID
    user_id: UUID
    order_number: str
    status: Literal["paid"]
    payment_reference: str
    currency: Literal["INR"]
    subtotal: Decimal
    shipping_address: ShippingAddressSnapshot
    confirmed_at: datetime


class PaymentCompletedEvent(BaseModel):
    event_id: UUID
    event_type: Literal["payment.completed.v1"] = "payment.completed.v1"
    order_id: UUID
    user_id: UUID
    order_number: str
    payment_id: str
    currency: Literal["INR"]
    subtotal: Decimal
    shipping_address: ShippingAddressSnapshot
    paid_at: datetime


class PaymentFailedEvent(BaseModel):
    event_id: UUID
    event_type: Literal["payment.failed.v1"] = "payment.failed.v1"
    order_id: UUID
    user_id: UUID
    payment_id: str
    amount_paise: int
    currency: Literal["INR"]
    failure_reason: str
    occurred_at: datetime


class PaymentCheckoutResponse(BaseModel):
    payment_id: UUID
    order_id: UUID
    order_number: str
    gateway_order_id: str
    key_id: str
    amount_paise: int
    currency: Literal["INR"]
    reservation_expires_at: datetime


class PaymentVerifyRequest(InputModel):
    razorpay_order_id: Annotated[str, Field(min_length=1, max_length=64)]
    razorpay_payment_id: Annotated[str, Field(min_length=1, max_length=64)]
    razorpay_signature: Annotated[str, Field(min_length=1, max_length=256)]


class PaymentFailureRequest(InputModel):
    razorpay_order_id: Annotated[str, Field(min_length=1, max_length=64)]
    razorpay_payment_id: Annotated[str, Field(min_length=1, max_length=64)]


PaymentStatus = Literal[
    "creating",
    "created",
    "authorized",
    "captured",
    "failed",
    "late_payment",
    "refund_pending",
    "refunded",
]


class PaymentEventResponse(BaseModel):
    event_type: str
    note: str
    provider_reference: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentResponse(BaseModel):
    id: UUID
    order_id: UUID
    gateway_order_id: str | None
    gateway_payment_id: str | None
    amount_paise: int
    currency: Literal["INR"]
    status: PaymentStatus
    failure_reason: str | None
    refund_id: str | None
    events: list[PaymentEventResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentPage(BaseModel):
    items: list[PaymentResponse]
    total: int


class AdminPaymentResponse(BaseModel):
    id: UUID
    order_id: UUID
    user_id: UUID
    amount_paise: int
    currency: Literal["INR"]
    status: PaymentStatus
    gateway_order_reference: str | None
    gateway_payment_reference: str | None
    refund_reference: str | None
    created_at: datetime
    updated_at: datetime


class AdminPaymentPage(BaseModel):
    items: list[AdminPaymentResponse]
    total: int
    offset: int
    limit: int


class PaymentResult(BaseModel):
    payment_id: UUID
    order_id: UUID
    status: Literal["paid", "failed", "refund_pending", "refunded"]
    amount_paise: int
    currency: Literal["INR"]
    message: str
