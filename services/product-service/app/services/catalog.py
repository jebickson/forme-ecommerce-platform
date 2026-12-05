import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Product
from app.repositories.catalog import CatalogRepository
from app.schemas import CategoryCreate, CategoryUpdate, ProductCreate, ProductUpdate


class CatalogService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = CatalogRepository(session)

    async def list_categories(self) -> list[Category]:
        return await self.repository.list_categories()

    async def get_category(self, category_id: uuid.UUID) -> Category:
        category = await self.repository.get_category(category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        return category

    async def create_category(self, data: CategoryCreate) -> Category:
        category = Category(**data.model_dump())
        await self.repository.add_category(category)
        await self._flush_or_conflict("Category name already exists")
        return category

    async def update_category(
        self,
        category_id: uuid.UUID,
        data: CategoryUpdate,
    ) -> Category:
        category = await self.get_category(category_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(category, field, value)
        await self._flush_or_conflict("Category name already exists")
        await self.session.refresh(category)
        return category

    async def delete_category(self, category_id: uuid.UUID) -> None:
        category = await self.get_category(category_id)
        if await self.repository.category_is_used(category_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Category is assigned to one or more products",
            )
        await self.session.delete(category)
        await self._flush_or_conflict("Category could not be deleted")

    async def list_products(
        self,
        *,
        query: str | None,
        category_id: uuid.UUID | None,
        min_price: Decimal | None,
        max_price: Decimal | None,
        offset: int,
        limit: int,
    ) -> tuple[list[Product], int]:
        return await self.repository.list_products(
            query=query,
            category_id=category_id,
            min_price=min_price,
            max_price=max_price,
            offset=offset,
            limit=limit,
        )

    async def get_product(self, product_id: uuid.UUID) -> Product:
        product = await self.repository.get_product(product_id)
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        return product

    async def create_product(self, data: ProductCreate) -> Product:
        await self._validate_category(data.category_id)
        values = data.model_dump()
        values["image_urls"] = [str(url) for url in data.image_urls]
        product = Product(**values)
        await self.repository.add_product(product)
        await self._flush_or_conflict("A product with this SKU already exists")
        return product

    async def update_product(
        self,
        product_id: uuid.UUID,
        data: ProductUpdate,
    ) -> Product:
        product = await self.get_product(product_id)
        values = data.model_dump(exclude_unset=True)
        if "category_id" in values:
            await self._validate_category(data.category_id)
        if "image_urls" in values and data.image_urls is not None:
            values["image_urls"] = [str(url) for url in data.image_urls]
        for field, value in values.items():
            setattr(product, field, value)
        await self._flush_or_conflict("A product with this SKU already exists")
        await self.session.refresh(product)
        return product

    async def delete_product(self, product_id: uuid.UUID) -> None:
        product = await self.get_product(product_id)
        await self.session.delete(product)
        await self._flush_or_conflict("Product could not be deleted")

    async def _validate_category(self, category_id: uuid.UUID | None) -> None:
        if (
            category_id is not None
            and await self.repository.get_category(category_id) is None
        ):
            raise HTTPException(status_code=404, detail="Category not found")

    async def _flush_or_conflict(self, detail: str) -> None:
        try:
            await self.session.flush()
        except IntegrityError as error:
            await self.session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            ) from error
