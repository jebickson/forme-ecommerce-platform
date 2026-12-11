from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
)


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProductSnapshot(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    category_id: UUID | None
    name: str
    description: str | None
    sku: str
    price: Decimal
    stock_quantity: int
    image_urls: list[HttpUrl]
    created_at: datetime
    updated_at: datetime


class CartRecord(BaseModel):
    product: ProductSnapshot
    quantity: int = Field(ge=1)
    is_available: bool = True

    @field_validator("product", mode="before")
    @classmethod
    def restore_empty_images(cls, product):
        # Redis Lua cjson re-encodes an empty array as an empty object.
        if isinstance(product, dict) and product.get("image_urls") == {}:
            return {**product, "image_urls": []}
        return product


class CartAddRequest(InputModel):
    product_id: UUID
    quantity: int = Field(default=1, ge=1, le=100)


class CartQuantityRequest(InputModel):
    quantity: int = Field(ge=1, le=100)


class GuestCartItem(InputModel):
    product_id: UUID
    quantity: int = Field(ge=1, le=100)


class GuestCartMergeRequest(InputModel):
    merge_id: UUID
    items: list[GuestCartItem] = Field(max_length=100)

    @field_validator("items")
    @classmethod
    def require_unique_products(
        cls,
        items: list[GuestCartItem],
    ) -> list[GuestCartItem]:
        product_ids = [item.product_id for item in items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("A guest cart may contain each product only once.")
        return items


class CartLine(BaseModel):
    product: ProductSnapshot
    quantity: int
    is_available: bool
    line_subtotal: Decimal


class CartResponse(BaseModel):
    items: list[CartLine]
    subtotal: Decimal
    item_count: int
    currency: Literal["INR"] = "INR"
    checkout_version: UUID | None = None


class CheckoutClearRequest(InputModel):
    version: UUID


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    redis: Literal["ok"]
