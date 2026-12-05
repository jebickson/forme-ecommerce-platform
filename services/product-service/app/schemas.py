import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

ProductName = Annotated[str, Field(min_length=1, max_length=200)]
CategoryName = Annotated[str, Field(min_length=1, max_length=120)]
ProductSku = Annotated[str, Field(min_length=1, max_length=64)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryCreate(InputModel):
    name: CategoryName
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Category name cannot be blank")
        return value


class CategoryUpdate(InputModel):
    name: CategoryName | None = None
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Category name cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("Category name cannot be blank")
        return value


class CategoryResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductCreate(InputModel):
    name: ProductName
    description: str | None = Field(default=None, max_length=2000)
    sku: ProductSku
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    stock_quantity: int = Field(default=0, ge=0)
    category_id: uuid.UUID | None = None
    image_urls: list[HttpUrl] = Field(default_factory=list, max_length=20)

    @field_validator("name", "sku")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class ProductUpdate(InputModel):
    name: ProductName | None = None
    description: str | None = Field(default=None, max_length=2000)
    sku: ProductSku | None = None
    price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    stock_quantity: int | None = Field(default=None, ge=0)
    category_id: uuid.UUID | None = None
    image_urls: list[HttpUrl] | None = Field(default=None, max_length=20)

    @field_validator("name", "sku")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Value cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @model_validator(mode="before")
    @classmethod
    def reject_null_non_nullable_fields(cls, value: object) -> object:
        if isinstance(value, dict):
            non_nullable = {
                "price",
                "stock_quantity",
                "image_urls",
            }
            if any(value.get(field) is None for field in non_nullable & value.keys()):
                raise ValueError("Non-nullable fields cannot be null")
        return value


class ProductResponse(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID | None
    name: str
    description: str | None
    sku: str
    price: Decimal
    stock_quantity: int
    image_urls: list[HttpUrl]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductPage(BaseModel):
    items: list[ProductResponse]
    total: int
    offset: int
    limit: int


class InventoryReservationItem(InputModel):
    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=1000)
    expected_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class InventoryReservationRequest(InputModel):
    reservation_id: uuid.UUID
    expires_at: datetime
    items: list[InventoryReservationItem] = Field(min_length=1, max_length=100)

    @field_validator("expires_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone.")
        return value.astimezone(UTC)

    @field_validator("items")
    @classmethod
    def require_unique_products(
        cls,
        items: list[InventoryReservationItem],
    ) -> list[InventoryReservationItem]:
        product_ids = [item.product_id for item in items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("A reservation may include each product only once.")
        return items


class InventoryReleaseRequest(InputModel):
    reason: str = Field(pattern="^(cancelled|expired)$")


class InventoryCommitResponse(BaseModel):
    reservation_id: uuid.UUID
    status: str


class InventoryReservationResponse(BaseModel):
    reservation_id: uuid.UUID
    status: str
    expires_at: datetime | None
    released_items: int = 0
