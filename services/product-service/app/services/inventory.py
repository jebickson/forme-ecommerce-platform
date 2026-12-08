import asyncio
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.inventory_movements import record_stock_movement
from app.models import InventoryReservation, Product
from app.schemas import InventoryReservationRequest

logger = logging.getLogger(__name__)


class InventoryService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def reserve(
        self,
        request: InventoryReservationRequest,
    ) -> tuple[str, datetime]:
        await self._lock_reservation_id(request.reservation_id)
        now = datetime.now(UTC)
        if request.expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The reservation expiration has already passed.",
            )
        if request.expires_at > now + timedelta(
            seconds=settings.max_inventory_reservation_seconds
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The requested reservation duration is too long.",
            )

        existing = await self._reservation_rows(request.reservation_id, lock=True)
        if existing:
            if not self._matches(existing, request):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This reservation ID was used for different items.",
                )
            if all(row.status == "reserved" for row in existing) and (
                self._as_utc(existing[0].expires_at) > now
            ):
                return "reserved", existing[0].expires_at
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This reservation has already been released or expired.",
            )

        product_ids = [item.product_id for item in request.items]
        result = await self._session.scalars(
            select(Product)
            .where(Product.id.in_(product_ids))
            .order_by(Product.id)
            .with_for_update()
        )
        products = {product.id: product for product in result.all()}
        now = datetime.now(UTC)
        if request.expires_at <= now:
            raise HTTPException(409, "The reservation expired while waiting for inventory.")

        # A concurrent retry can finish while this request waits for product locks.
        existing = await self._reservation_rows(request.reservation_id, lock=True)
        if existing:
            if self._matches(existing, request) and all(
                row.status == "reserved" and self._as_utc(row.expires_at) > now
                for row in existing
            ):
                return "reserved", existing[0].expires_at
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This reservation ID conflicts with another reservation.",
            )

        for item in request.items:
            product = products.get(item.product_id)
            if product is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="A product in this order no longer exists.",
                )
            if not product.is_active or not product.is_published:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="A product in this order is no longer available.")
            if product.price != item.expected_price:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"The price for {product.name} has changed.",
                )
            if product.stock_quantity < item.quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock for {product.name}.",
                )

        reservations = []
        for item in request.items:
            product = products[item.product_id]
            before = product.stock_quantity
            product.stock_quantity -= item.quantity
            await record_stock_movement(self._session, product, before, "reserved", "Checkout reservation", reservation_id=request.reservation_id)
            reservations.append(
                InventoryReservation(
                    reservation_id=request.reservation_id,
                    product_id=item.product_id,
                    quantity=item.quantity,
                    expected_price=item.expected_price,
                    expires_at=request.expires_at,
                    status="reserved",
                )
            )
        self._session.add_all(reservations)
        try:
            await self._session.flush()
        except IntegrityError:
            await self._session.rollback()
            existing = await self._reservation_rows(request.reservation_id, lock=True)
            if existing and self._matches(existing, request) and all(
                row.status == "reserved" and self._as_utc(row.expires_at) > now
                for row in existing
            ):
                return "reserved", existing[0].expires_at
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This reservation ID conflicts with another reservation.",
            ) from None
        return "reserved", request.expires_at

    async def release(
        self,
        reservation_id: UUID,
        reason: str,
    ) -> tuple[str, datetime | None, int]:
        await self._lock_reservation_id(reservation_id)
        reservations = await self._reservation_rows(reservation_id, lock=True)
        if reason == "restocked" and any(row.return_case_id for row in reservations):
            raise HTTPException(409, "This order already has a returned stock adjustment.")
        if not reservations:
            if reason == "restocked":
                raise HTTPException(status_code=404, detail="Committed inventory reservation was not found.")
            return "released", None, 0

        if reason == "expired" and self._as_utc(reservations[0].expires_at) > datetime.now(UTC):
            raise HTTPException(409, "This reservation has not expired.")

        if reason == "restocked" and any(row.status not in {"committed", "released"} for row in reservations):
            raise HTTPException(status_code=409, detail="Only committed inventory can be restocked.")
        source_status = "committed" if reason == "restocked" else "reserved"
        product_ids = sorted(
            {row.product_id for row in reservations if row.status == source_status}
        )
        products: dict[UUID, Product] = {}
        if product_ids:
            result = await self._session.scalars(
                select(Product)
                .where(Product.id.in_(product_ids))
                .order_by(Product.id)
                .with_for_update()
            )
            products = {product.id: product for product in result.all()}

        released_items = 0
        for reservation in reservations:
            if reservation.status != source_status:
                continue
            product = products.get(reservation.product_id)
            if product is not None:
                before = product.stock_quantity
                product.stock_quantity += reservation.quantity
                kind, explanation = {
                    "expired": ("expired", "Checkout reservation expired"),
                    "cancelled": ("released", "Order cancelled before payment"),
                    "restocked": ("restocked", "Approved stock restoration"),
                }[reason]
                await record_stock_movement(self._session, product, before, kind, explanation, reservation_id=reservation_id)
            reservation.status = "expired" if reason == "expired" else "released"
            released_items += 1

        await self._session.flush()
        return reservations[0].status, reservations[0].expires_at, released_items

    async def restock_return(self, reservation_id: UUID, case_id: UUID, items) -> None:
        await self._lock_reservation_id(reservation_id)
        rows = await self._reservation_rows(reservation_id, lock=True)
        selected = {item.product_id: item.quantity for item in items}
        reservations = {row.product_id: row for row in rows}
        if len(selected) != len(items) or any(
            product not in reservations or reservations[product].status != "committed"
            or quantity > reservations[product].quantity
            for product, quantity in selected.items()
        ):
            raise HTTPException(409, "Return quantities do not match committed inventory.")
        prior = {row.product_id: row.returned_quantity for row in rows if row.return_case_id == case_id}
        if prior == selected:
            return
        if any(row.return_case_id for row in rows):
            raise HTTPException(409, "A different stock adjustment already exists for this order.")
        products = await self._session.scalars(
            select(Product).where(Product.id.in_(selected)).order_by(Product.id).with_for_update()
        )
        for product in products:
            quantity = selected[product.id]
            before = product.stock_quantity
            product.stock_quantity += quantity
            reservations[product.id].return_case_id = case_id
            reservations[product.id].returned_quantity = quantity
            await record_stock_movement(self._session, product, before, "returned", "Approved restockable return", reservation_id=reservation_id)
        await self._session.flush()

    async def commit(self, reservation_id: UUID) -> str:
        await self._lock_reservation_id(reservation_id)
        reservations = await self._reservation_rows(reservation_id, lock=True)
        if not reservations:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Inventory reservation was not found.",
            )
        if all(row.status == "committed" for row in reservations):
            return "committed"
        if not all(row.status == "reserved" for row in reservations):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Inventory reservation is no longer active.",
            )
        committed_at = datetime.now(UTC)
        if self._as_utc(reservations[0].expires_at) <= committed_at:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Inventory reservation has expired.",
            )
        products = {
            product.id: product
            for product in await self._session.scalars(
                select(Product).where(Product.id.in_([row.product_id for row in reservations]))
                .order_by(Product.id).with_for_update()
            )
        }
        for reservation in reservations:
            reservation.status = "committed"
            reservation.committed_at = committed_at
            product = products[reservation.product_id]
            await record_stock_movement(self._session, product, product.stock_quantity, "sold", "Verified payment committed reserved stock", quantity=reservation.quantity, reservation_id=reservation_id)
        await self._session.flush()
        return "committed"

    async def _lock_reservation_id(self, reservation_id: UUID) -> None:
        if self._session.get_bind().dialect.name == "postgresql":
            await self._session.execute(
                select(
                    func.pg_advisory_xact_lock(
                        func.hashtextextended(str(reservation_id), 0)
                    )
                )
            )

    async def _reservation_rows(
        self,
        reservation_id: UUID,
        *,
        lock: bool,
    ) -> list[InventoryReservation]:
        query = (
            select(InventoryReservation)
            .where(InventoryReservation.reservation_id == reservation_id)
            .order_by(InventoryReservation.product_id)
        )
        if lock:
            query = query.with_for_update()
        result = await self._session.scalars(query)
        return list(result.all())

    @staticmethod
    def _matches(
        rows: list[InventoryReservation],
        request: InventoryReservationRequest,
    ) -> bool:
        stored = {
            row.product_id: (
                row.quantity,
                Decimal(row.expected_price),
                InventoryService._as_utc(row.expires_at),
            )
            for row in rows
        }
        requested = {
            item.product_id: (
                item.quantity,
                item.expected_price,
                InventoryService._as_utc(request.expires_at),
            )
            for item in request.items
        }
        return stored == requested

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


async def expire_due_reservations(limit: int = 100) -> int:
    async with AsyncSessionLocal() as session:
        reservation_ids = list(await session.scalars(
            select(InventoryReservation.reservation_id)
            .where(InventoryReservation.status == "reserved", InventoryReservation.expires_at <= datetime.now(UTC))
            .group_by(InventoryReservation.reservation_id)
            .order_by(func.min(InventoryReservation.expires_at), InventoryReservation.reservation_id)
            .limit(limit)
        ))
    released = 0
    for reservation_id in reservation_ids:
        async with AsyncSessionLocal.begin() as session:
            _, _, items = await InventoryService(session).release(reservation_id, "expired")
            released += items
    return released


async def inventory_expiry_loop() -> None:
    while True:
        try:
            await expire_due_reservations()
        except Exception:
            logger.exception("Inventory expiry scan failed.")
        await asyncio.sleep(20)
