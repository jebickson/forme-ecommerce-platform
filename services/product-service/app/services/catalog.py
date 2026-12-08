import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_movements import record_stock_movement
from app.models import AdminAuditLog, Category, InventoryReservation, Product
from app.repositories.catalog import CatalogRepository
from app.schemas import CategoryCreate, CategoryUpdate, ProductCreate, ProductUpdate
from app.search import invalidate_search_suggestions


class CatalogService:
    def __init__(self, session: AsyncSession, search_cache=None) -> None:
        self.session = session
        self.search_cache = search_cache
        self.repository = CatalogRepository(session)

    async def list_categories(self) -> list[Category]:
        return await self.repository.list_categories()

    async def get_category(self, category_id: uuid.UUID) -> Category:
        category = await self.repository.get_category(category_id)
        if category is None:
            raise HTTPException(status_code=404, detail="Category not found")
        return category

    async def create_category(self, data: CategoryCreate) -> Category:
        await self._validate_category_parent(data.parent_id, None)
        values = data.model_dump()
        values["image_url"] = str(data.image_url) if data.image_url else None
        category = Category(**values)
        await self.repository.add_category(category)
        await self._flush_or_conflict("Category name already exists")
        await invalidate_search_suggestions(self.search_cache)
        return category

    async def update_category(
        self,
        category_id: uuid.UUID,
        data: CategoryUpdate,
    ) -> Category:
        category = await self.get_category(category_id)
        values = data.model_dump(exclude_unset=True)
        if "parent_id" in values:
            await self._validate_category_parent(data.parent_id, category_id)
        if "image_url" in values:
            values["image_url"] = (
                str(data.image_url) if data.image_url is not None else None
            )
        for field, value in values.items():
            setattr(category, field, value)
        await self._flush_or_conflict("Category name already exists")
        await self.session.refresh(category)
        await invalidate_search_suggestions(self.search_cache)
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
        await invalidate_search_suggestions(self.search_cache)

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

    async def create_product(self, data: ProductCreate, actor_id: uuid.UUID | None = None) -> Product:
        await self._validate_category(data.category_id)
        if data.compare_at_price is not None and data.compare_at_price < data.price:
            raise HTTPException(status_code=422, detail="Original price must be greater than or equal to the current price.")
        values = data.model_dump()
        values["image_urls"] = [str(url) for url in data.image_urls]
        product = Product(**values)
        await self.repository.add_product(product)
        await self._flush_or_conflict("A product with this SKU already exists")
        await record_stock_movement(self.session, product, 0, "opening_balance", "Initial product stock", actor_id=actor_id)
        await invalidate_search_suggestions(self.search_cache)
        return product

    async def update_product(
        self,
        product_id: uuid.UUID,
        data: ProductUpdate,
        actor_id: uuid.UUID | None = None,
    ) -> Product:
        product = await self._lock_product(product_id)
        values = data.model_dump(exclude_unset=True)
        expected_stock = values.pop("expected_stock_quantity", None)
        stock_reason = (values.pop("stock_adjustment_reason", None) or "").strip()
        before = product.stock_quantity
        was_visible = product.is_active and product.is_published
        if expected_stock is not None and product.stock_quantity != expected_stock:
            raise HTTPException(
                status_code=409,
                detail="Stock changed since this product was opened. Reload and try again.",
            )
        if "category_id" in values:
            await self._validate_category(data.category_id)
        if "image_urls" in values and data.image_urls is not None:
            values["image_urls"] = [str(url) for url in data.image_urls]
        if values.get("stock_quantity", before) != before and len(stock_reason) < 4:
            raise HTTPException(status_code=422, detail="A reason is required for a stock adjustment.")
        for field, value in values.items():
            setattr(product, field, value)
        if product.compare_at_price is not None and product.compare_at_price < product.price:
            raise HTTPException(status_code=422, detail="Original price must be greater than or equal to the current price.")
        await self._flush_or_conflict("A product with this SKU already exists")
        if product.stock_quantity != before:
            await record_stock_movement(self.session, product, before, "adjusted", stock_reason, actor_id=actor_id)
        elif not was_visible and product.is_active and product.is_published and product.stock_quantity:
            from app.stock_alerts import queue_stock_alerts

            await queue_stock_alerts(self.session, product, 0)
        await self.session.refresh(product)
        await invalidate_search_suggestions(self.search_cache)
        return product

    async def delete_product(self, product_id: uuid.UUID) -> None:
        product = await self._lock_product(product_id)
        reservation = await self.session.scalar(
            select(InventoryReservation.id)
            .where(
                InventoryReservation.product_id == product_id,
                InventoryReservation.status == "reserved",
            )
            .limit(1)
        )
        if reservation is not None:
            raise HTTPException(status_code=409, detail="Product has active stock reservations")
        await self.session.delete(product)
        await self._flush_or_conflict("Product could not be deleted")
        await invalidate_search_suggestions(self.search_cache)

    async def record_admin_action(
        self,
        actor_id: uuid.UUID,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        details: dict[str, object],
    ) -> None:
        self.session.add(
            AdminAuditLog(
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details,
            )
        )
        await self.session.flush()

    async def admin_metrics(self, low_stock_threshold: int) -> dict[str, int]:
        total = await self.session.scalar(select(func.count()).select_from(Product))
        low_stock = await self.session.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.stock_quantity <= low_stock_threshold)
        )
        out_of_stock = await self.session.scalar(
            select(func.count()).select_from(Product).where(Product.stock_quantity == 0)
        )
        categories = await self.session.scalar(
            select(func.count()).select_from(Category)
        )
        return {
            "total_products": total or 0,
            "low_stock_products": low_stock or 0,
            "out_of_stock_products": out_of_stock or 0,
            "total_categories": categories or 0,
        }

    async def _lock_product(self, product_id: uuid.UUID) -> Product:
        product = await self.session.scalar(
            select(Product)
            .where(Product.id == product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        return product

    async def _validate_category(self, category_id: uuid.UUID | None) -> None:
        if (
            category_id is not None
            and await self.repository.get_category(category_id) is None
        ):
            raise HTTPException(status_code=404, detail="Category not found")

    async def _validate_category_parent(self, parent_id: uuid.UUID | None, category_id: uuid.UUID | None) -> None:
        if parent_id is None:
            return
        if parent_id == category_id:
            raise HTTPException(status_code=422, detail="A category cannot be its own parent.")
        parent = await self.repository.get_category(parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Parent category not found.")
        if parent.parent_id is not None:
            raise HTTPException(status_code=422, detail="Subcategories can only be one level deep.")

    async def _flush_or_conflict(self, detail: str) -> None:
        try:
            await self.session.flush()
        except IntegrityError as error:
            await self.session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            ) from error
