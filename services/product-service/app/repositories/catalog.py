import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, Product


class CatalogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_categories(self) -> list[Category]:
        result = await self.session.scalars(
            select(Category).order_by(Category.name)
        )
        return list(result.all())

    async def get_category(self, category_id: uuid.UUID) -> Category | None:
        return await self.session.get(Category, category_id)

    async def add_category(self, category: Category) -> None:
        self.session.add(category)

    async def category_is_used(self, category_id: uuid.UUID) -> bool:
        result = await self.session.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.category_id == category_id)
        )
        return bool(result)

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
        filters = []
        if query:
            pattern = f"%{query}%"
            filters.append(
                or_(
                    Product.name.ilike(pattern),
                    Product.description.ilike(pattern),
                    Product.sku.ilike(pattern),
                )
            )
        if category_id is not None:
            filters.append(Product.category_id == category_id)
        if min_price is not None:
            filters.append(Product.price >= min_price)
        if max_price is not None:
            filters.append(Product.price <= max_price)

        total = await self.session.scalar(
            select(func.count()).select_from(Product).where(*filters)
        )
        result = await self.session.scalars(
            select(Product)
            .where(*filters)
            .order_by(Product.created_at.desc(), Product.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all()), int(total or 0)

    async def get_product(self, product_id: uuid.UUID) -> Product | None:
        return await self.session.get(Product, product_id)

    async def add_product(self, product: Product) -> None:
        self.session.add(product)
