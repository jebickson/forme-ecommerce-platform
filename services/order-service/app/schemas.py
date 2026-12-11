import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


AddressText = Annotated[str, Field(min_length=1, max_length=250)]


class AddressCreate(InputModel):
    recipient_name: Annotated[str, Field(min_length=1, max_length=160)]
    phone: Annotated[str, Field(min_length=7, max_length=32)]
    address_line1: AddressText
    address_line2: str | None = Field(default=None, max_length=250)
    city: Annotated[str, Field(min_length=1, max_length=120)]
    state: Annotated[str, Field(min_length=1, max_length=120)]
    postal_code: Annotated[str, Field(min_length=3, max_length=16)]
    country: Annotated[str, Field(min_length=1, max_length=100)] = "India"
    is_default: bool = False

    @field_validator(
        "recipient_name",
        "phone",
        "address_line1",
        "address_line2",
        "city",
        "state",
        "postal_code",
        "country",
    )
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("This field cannot be blank.")
        return trimmed

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not re.fullmatch(r"[+\d][\d\s()-]{6,30}", value):
            raise ValueError("Enter a valid phone number.")
        return value


class AddressUpdate(InputModel):
    recipient_name: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    phone: Annotated[str, Field(min_length=7, max_length=32)] | None = None
    address_line1: AddressText | None = None
    address_line2: str | None = Field(default=None, max_length=250)
    city: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    state: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    postal_code: Annotated[str, Field(min_length=3, max_length=16)] | None = None
    country: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    is_default: bool | None = None

    @field_validator(
        "recipient_name",
        "phone",
        "address_line1",
        "address_line2",
        "city",
        "state",
        "postal_code",
        "country",
    )
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("This field cannot be blank.")
        return trimmed

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[+\d][\d\s()-]{6,30}", value):
            raise ValueError("Enter a valid phone number.")
        return value

    @model_validator(mode="after")
    def require_changes(self) -> "AddressUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self

    @model_validator(mode="before")
    @classmethod
    def reject_null_required_fields(cls, value: object) -> object:
        if isinstance(value, dict):
            optional_fields = {"address_line2"}
            if any(
                item is None
                for key, item in value.items()
                if key not in optional_fields
            ):
                raise ValueError("Required address fields cannot be null.")
        return value


class AddressResponse(BaseModel):
    id: UUID
    recipient_name: str
    phone: str
    address_line1: str
    address_line2: str | None
    city: str
    state: str
    postal_code: str
    country: str
    is_default: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderCreate(InputModel):
    address_id: UUID
    coupon_code: str | None = Field(default=None, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$")
    expected_discount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class ProductSnapshot(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    name: str
    description: str | None = None
    sku: str
    price: Decimal
    stock_quantity: int
    image_urls: list[HttpUrl] = Field(default_factory=list)


class CartLine(BaseModel):
    product: ProductSnapshot
    quantity: int = Field(ge=1)
    is_available: bool = True


class CartResponse(BaseModel):
    items: list[CartLine]
    checkout_version: UUID | None = None


class ReservationItem(InputModel):
    product_id: UUID
    quantity: int = Field(ge=1, le=1000)
    expected_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class ReservationRequest(InputModel):
    reservation_id: UUID
    expires_at: datetime
    items: list[ReservationItem] = Field(min_length=1, max_length=100)

    @field_validator("expires_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone.")
        return value

    @field_validator("items")
    @classmethod
    def require_unique_products(
        cls,
        items: list[ReservationItem],
    ) -> list[ReservationItem]:
        if len({item.product_id for item in items}) != len(items):
            raise ValueError("Each product may only appear once.")
        return items


class ReservationResponse(BaseModel):
    reservation_id: UUID
    status: str


class ReservationReleaseRequest(InputModel):
    reason: Literal["cancelled", "expired", "restocked"]


class AddressSnapshot(BaseModel):
    recipient_name: str
    phone: str
    address_line1: str
    address_line2: str | None
    city: str
    state: str
    postal_code: str
    country: str


class OrderItemResponse(BaseModel):
    product_id: UUID
    product_name: str
    sku: str
    image_url: str | None
    unit_price: Decimal
    quantity: int
    line_subtotal: Decimal

    model_config = ConfigDict(from_attributes=True)


class OrderStatusEventResponse(BaseModel):
    status: str
    note: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


OrderStatus = Literal[
    "reservation_pending",
    "pending_payment",
    "cancellation_pending",
    "expiry_pending",
    "cancelled",
    "expired",
    "reservation_failed",
    "paid",
]


class OrderResponse(BaseModel):
    id: UUID
    order_number: str
    status: OrderStatus
    currency: Literal["INR"]
    subtotal: Decimal
    coupon_code: str | None = None
    discount_amount: Decimal = Decimal("0.00")
    shipping_address: AddressSnapshot
    reservation_expires_at: datetime
    failure_reason: str | None
    payment_reference: str | None = None
    items: list[OrderItemResponse]
    status_history: list[OrderStatusEventResponse]
    created_at: datetime
    updated_at: datetime


class CreateOrderResponse(BaseModel):
    order: OrderResponse
    cart_cleared: bool


class OrderPage(BaseModel):
    items: list[OrderResponse]
    total: int
    offset: int
    limit: int


class AdminOrderResponse(OrderResponse):
    user_id: UUID


class AdminOrderPage(BaseModel):
    items: list[AdminOrderResponse]
    total: int
    offset: int
    limit: int


class PaymentCapturedRequest(InputModel):
    order_id: UUID
    user_id: UUID
    payment_id: Annotated[str, Field(min_length=1, max_length=64)]
    amount_paise: int = Field(gt=0)
    currency: Literal["INR"]


class PaymentCapturedResponse(BaseModel):
    order_id: UUID
    user_id: UUID
    order_number: str
    status: Literal["paid"]
    payment_reference: str
    currency: Literal["INR"]
    subtotal: Decimal
    shipping_address: AddressSnapshot
    confirmed_at: datetime
