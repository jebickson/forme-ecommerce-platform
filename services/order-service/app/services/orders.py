import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.clients import DownstreamError, InventoryRejected, OrderClients
from app.config import settings
from app.models import (
    Order,
    OrderItem,
    OrderOutboxEvent,
    OrderStatusEvent,
    ShippingAddress,
)
from app.schemas import (
    AddressSnapshot,
    CreateOrderResponse,
    OrderPage,
    OrderResponse,
    ReservationItem,
    ReservationRequest,
)

logger = logging.getLogger(__name__)


class OrderService:
    def __init__(
        self,
        session: AsyncSession,
        clients: OrderClients,
    ) -> None:
        self._session = session
        self._clients = clients

    async def create(
        self,
        user_id: uuid.UUID,
        address_id: uuid.UUID,
        idempotency_key: str,
        access_token: str,
    ) -> CreateOrderResponse:
        order = await self._find_by_idempotency(user_id, idempotency_key)
        if order is not None:
            if order.status == "pending_payment" and self._as_utc(
                order.reservation_expires_at
            ) <= datetime.now(UTC):
                await self._expire_reservation(order)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The inventory reservation expired. Start checkout again.",
                )
            if order.status == "reservation_pending":
                await self._complete_reservation(order)
            elif order.status == "reservation_failed":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=order.failure_reason or "Inventory could not be reserved.",
                )
            cart_cleared = (
                await self._clear_cart(access_token)
                if order.status == "pending_payment"
                else False
            )
            return CreateOrderResponse(
                order=self._to_response(order),
                cart_cleared=cart_cleared,
            )

        address = await self._session.scalar(
            select(ShippingAddress).where(
                ShippingAddress.id == address_id,
                ShippingAddress.user_id == user_id,
            )
        )
        if address is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Shipping address was not found.",
            )

        try:
            cart = await self._clients.cart.get_cart(access_token)
        except DownstreamError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail=str(error),
            ) from error
        if not cart.items:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Your shopping cart is empty.",
            )

        product_snapshots = []
        for line in cart.items:
            if not line.is_available:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"{line.product.name} is no longer available.",
                )
            try:
                product = await self._clients.products.get_product(line.product.id)
            except InventoryRejected as error:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=str(error),
                ) from error
            except DownstreamError as error:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=str(error),
                ) from error
            if line.quantity > product.stock_quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Only {product.stock_quantity} of {product.name} remain.",
                )
            product_snapshots.append((product, line.quantity))

        now = datetime.now(UTC)
        reservation_expires_at = now + timedelta(
            seconds=settings.reservation_ttl_seconds
        )
        order_id = uuid.uuid4()
        order = Order(
            id=order_id,
            user_id=user_id,
            address_id=address.id,
            order_number=f"FORM-{now:%Y%m%d}-{order_id.hex[:8].upper()}",
            idempotency_key=idempotency_key,
            status="reservation_pending",
            currency="INR",
            subtotal=Decimal("0.00"),
            shipping_address=AddressSnapshot.model_validate(
                self._address_snapshot(address)
            ).model_dump(),
            reservation_expires_at=reservation_expires_at,
            created_at=now,
            updated_at=now,
        )
        subtotal = Decimal("0.00")
        for product, quantity in product_snapshots:
            line_subtotal = product.price * quantity
            subtotal += line_subtotal
            order.items.append(
                OrderItem(
                    product_id=product.id,
                    product_name=product.name,
                    sku=product.sku,
                    image_url=str(product.image_urls[0])
                    if product.image_urls
                    else None,
                    unit_price=product.price,
                    quantity=quantity,
                    line_subtotal=line_subtotal,
                )
            )
        order.subtotal = subtotal
        order.status_events.append(
            OrderStatusEvent(
                status="reservation_pending",
                note="Order recorded; inventory reservation is being confirmed.",
                created_at=now,
            )
        )
        self._session.add(order)
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            existing = await self._find_by_idempotency(user_id, idempotency_key)
            if existing is None:
                raise
            order = existing

        if order.status == "reservation_pending":
            await self._complete_reservation(order)
        cart_cleared = (
            await self._clear_cart(access_token)
            if order.status == "pending_payment"
            else False
        )
        return CreateOrderResponse(
            order=self._to_response(order),
            cart_cleared=cart_cleared,
        )

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> OrderPage:
        total = await self._session.scalar(
            select(func.count()).select_from(Order).where(Order.user_id == user_id)
        )
        result = await self._session.scalars(
            self._order_query()
            .where(Order.user_id == user_id)
            .order_by(Order.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return OrderPage(
            items=[self._to_response(order) for order in result.all()],
            total=total or 0,
            offset=offset,
            limit=limit,
        )

    async def get_for_user(
        self,
        user_id: uuid.UUID,
        order_id: uuid.UUID,
    ) -> OrderResponse:
        order = await self._session.scalar(
            self._order_query().where(
                Order.id == order_id,
                Order.user_id == user_id,
            )
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order was not found.",
            )
        return self._to_response(order)

    async def cancel_for_user(
        self,
        user_id: uuid.UUID,
        order_id: uuid.UUID,
    ) -> OrderResponse:
        order = await self._session.scalar(
            self._order_query(lock=True).where(
                Order.id == order_id,
                Order.user_id == user_id,
            )
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order was not found.",
            )
        if order.status == "cancelled":
            return self._to_response(order)
        if order.status not in {
            "pending_payment",
            "reservation_pending",
            "cancellation_pending",
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An order with status {order.status} cannot be cancelled.",
            )
        if order.status != "cancellation_pending":
            self._set_status(
                order,
                "cancellation_pending",
                "Cancellation requested; releasing reserved inventory.",
            )
            await self._session.commit()

        try:
            result = await self._clients.products.release(order.id, "cancelled")
        except DownstreamError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Cancellation is pending while inventory is released.",
            ) from error
        final_status = "expired" if result == "expired" else "cancelled"
        self._set_status(
            order,
            final_status,
            "Inventory reservation released; order is no longer active.",
        )
        await self._session.commit()
        return self._to_response(order)

    async def _complete_reservation(self, order: Order) -> None:
        if self._as_utc(order.reservation_expires_at) <= datetime.now(UTC):
            await self._expire_reservation(order)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The inventory reservation expired. Start checkout again.",
            )
        request = ReservationRequest(
            reservation_id=order.id,
            expires_at=order.reservation_expires_at,
            items=[
                ReservationItem(
                    product_id=item.product_id,
                    quantity=item.quantity,
                    expected_price=item.unit_price,
                )
                for item in order.items
            ],
        )
        try:
            await self._clients.products.reserve(request)
        except InventoryRejected as error:
            order.failure_reason = str(error)[:500]
            self._set_status(
                order,
                "reservation_failed",
                "Inventory validation failed; no order was confirmed.",
            )
            await self._session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(error),
            ) from error
        except DownstreamError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Your order is safely recorded and inventory confirmation will retry.",
            ) from error
        self._set_status(
            order,
            "pending_payment",
            "Inventory reserved. Payment has not been initiated.",
        )
        await self._session.commit()

    async def _expire_reservation(self, order: Order) -> None:
        try:
            await self._clients.products.release(order.id, "expired")
        except DownstreamError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The reservation expired and inventory release will retry.",
            ) from error
        self._set_status(
            order,
            "expired",
            "Inventory reservation expired before checkout completed.",
        )
        await self._session.commit()

    async def _clear_cart(self, access_token: str) -> bool:
        try:
            await self._clients.cart.clear_cart(access_token)
        except DownstreamError:
            logger.exception(
                "Order committed but cart could not be cleared; checkout retry can clear it"
            )
            return False
        return True

    async def _find_by_idempotency(
        self,
        user_id: uuid.UUID,
        idempotency_key: str,
    ) -> Order | None:
        return await self._session.scalar(
            self._order_query().where(
                Order.user_id == user_id,
                Order.idempotency_key == idempotency_key,
            )
        )

    def _order_query(self, *, lock: bool = False):
        query = select(Order).options(
            selectinload(Order.items),
            selectinload(Order.status_events),
        )
        if lock:
            query = query.with_for_update()
        return query

    @staticmethod
    def _address_snapshot(address: ShippingAddress) -> dict[str, str | None]:
        return {
            "recipient_name": address.recipient_name,
            "phone": address.phone,
            "address_line1": address.address_line1,
            "address_line2": address.address_line2,
            "city": address.city,
            "state": address.state,
            "postal_code": address.postal_code,
            "country": address.country,
        }

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def _set_status(self, order: Order, new_status: str, note: str) -> None:
        if order.status == new_status:
            return
        now = datetime.now(UTC)
        order.status = new_status
        order.updated_at = now
        order.status_events.append(
            OrderStatusEvent(status=new_status, note=note, created_at=now)
        )
        event_types = {
            "pending_payment": "order.confirmed.v1",
            "cancelled": "order.cancelled.v1",
        }
        event_type = event_types.get(new_status)
        if event_type is not None:
            event_id = uuid.uuid4()
            self._session.add(
                OrderOutboxEvent(
                    id=event_id,
                    event_key=f"order:{order.id}:{event_type}",
                    event_type=event_type,
                    payload={
                        "event_id": str(event_id),
                        "event_type": event_type,
                        "user_id": str(order.user_id),
                        "order_id": str(order.id),
                        "order_number": order.order_number,
                        "currency": order.currency,
                        "subtotal": str(order.subtotal),
                        "items": [
                            {
                                "product_name": item.product_name,
                                "quantity": item.quantity,
                                "unit_price": str(item.unit_price),
                                "line_subtotal": str(item.line_subtotal),
                                "image_url": item.image_url,
                            }
                            for item in order.items
                        ],
                        "occurred_at": now.isoformat(),
                    },
                )
            )

    @staticmethod
    def _to_response(order: Order) -> OrderResponse:
        return OrderResponse(
            id=order.id,
            order_number=order.order_number,
            status=order.status,
            currency=order.currency,
            subtotal=order.subtotal,
            shipping_address=AddressSnapshot.model_validate(order.shipping_address),
            reservation_expires_at=order.reservation_expires_at,
            failure_reason=order.failure_reason,
            payment_reference=order.payment_reference,
            items=order.items,
            status_history=order.status_events,
            created_at=order.created_at,
            updated_at=order.updated_at,
        )

    async def record_payment_capture(
        self,
        order_id: uuid.UUID,
        user_id: uuid.UUID,
        payment_id: str,
        amount_paise: int,
        currency: str,
    ) -> OrderResponse:
        order = await self._session.scalar(
            self._order_query(lock=True).where(Order.id == order_id)
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order was not found.",
            )
        if order.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order was not found.",
            )
        if order.status == "paid":
            if order.payment_reference == payment_id:
                return self._to_response(order)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A different payment has already been recorded for this order.",
            )
        if order.status != "pending_payment":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The order is no longer eligible for payment.",
            )
        if self._as_utc(order.reservation_expires_at) <= datetime.now(UTC):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The inventory reservation has expired.",
            )
        expected_paise = int(order.subtotal * 100)
        if currency != order.currency or amount_paise != expected_paise:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Captured payment amount does not match the order.",
            )
        try:
            inventory_status = await self._clients.products.commit(order.id)
        except InventoryRejected as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(error),
            ) from error
        except DownstreamError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Payment was captured; inventory confirmation will retry.",
            ) from error
        if inventory_status != "committed":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The inventory reservation could not be committed.",
            )
        order.payment_reference = payment_id
        self._set_status(
            order,
            "paid",
            "Payment captured and reserved inventory committed.",
        )
        await self._session.commit()
        return self._to_response(order)


async def retry_pending_reservations(
    session: AsyncSession, clients: OrderClients
) -> int:
    now = datetime.now(UTC)
    orders = await session.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_events))
        .where(
            Order.status == "reservation_pending",
            Order.reservation_expires_at > now,
        )
        .order_by(Order.created_at)
        .limit(25)
    )
    completed = 0
    service = OrderService(session, clients)
    for order in orders.all():
        try:
            await service._complete_reservation(order)
            completed += 1
        except HTTPException as error:
            if error.status_code != status.HTTP_503_SERVICE_UNAVAILABLE:
                logger.warning("Pending order %s could not reserve stock", order.id)
    return completed


async def release_finished_reservations(
    session: AsyncSession,
    clients: OrderClients,
) -> int:
    now = datetime.now(UTC)
    result = await session.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_events))
        .where(
            Order.status.in_(("pending_payment", "reservation_pending")),
            Order.reservation_expires_at <= now,
        )
        .order_by(Order.reservation_expires_at)
        .limit(50)
        .with_for_update(skip_locked=True)
    )
    orders = list(result.all())
    service = OrderService(session, clients)
    updated = 0
    for order in orders:
        service._set_status(
            order,
            "expiry_pending",
            "Reservation expired; releasing inventory.",
        )
    if orders:
        await session.commit()
    for order in orders:
        try:
            await clients.products.release(order.id, "expired")
        except DownstreamError:
            logger.exception(
                "Could not release expired inventory for order %s", order.id
            )
            continue
        final_status = "expired"
        service._set_status(
            order,
            final_status,
            "Reservation expired and inventory was released.",
        )
        updated += 1
    if orders:
        await session.commit()
    return updated


async def reconcile_release_requests(
    session: AsyncSession,
    clients: OrderClients,
) -> int:
    result = await session.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_events))
        .where(Order.status.in_(("cancellation_pending", "expiry_pending")))
        .order_by(Order.updated_at)
        .limit(50)
        .with_for_update(skip_locked=True)
    )
    orders = list(result.all())
    if orders:
        await session.commit()
    service = OrderService(session, clients)
    resolved = 0
    for order in orders:
        reason = "cancelled" if order.status == "cancellation_pending" else "expired"
        try:
            release_status = await clients.products.release(order.id, reason)
        except DownstreamError:
            logger.exception("Could not resolve reservation for order %s", order.id)
            continue
        final_status = "expired" if release_status == "expired" else reason
        service._set_status(
            order,
            final_status,
            "Inventory reservation was released.",
        )
        resolved += 1
    if orders:
        await session.commit()
    return resolved
