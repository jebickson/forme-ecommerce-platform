import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models import (
    AdminAuditLog,
    DeliveryOutboxEvent,
    ProcessedPaymentEvent,
    Shipment,
    ShipmentStatusEvent,
)
from app.schemas import (
    PaymentCompletedEvent,
    ShipmentPage,
    ShipmentResponse,
    ShipmentStatusUpdate,
)

logger = logging.getLogger(__name__)

STATUS_TRANSITIONS: dict[str, set[str]] = {
    "Processing": {"Packed", "Cancelled"},
    "Packed": {"Shipped", "Cancelled"},
    "Shipped": {"Out for Delivery"},
    "Out for Delivery": {"Delivered"},
    "Delivered": set(),
    "Cancelled": set(),
}


class DeliveryService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_from_payment_event(
        self,
        event: PaymentCompletedEvent,
    ) -> ShipmentResponse:
        processed = await self._session.get(ProcessedPaymentEvent, event.event_id)
        if processed is not None:
            if (
                processed.order_id != event.order_id
                or processed.payment_id != event.payment_id
            ):
                raise ValueError("A payment event ID was reused for different data.")
            existing = await self._get_by_order(event.order_id)
            if existing is None:
                raise RuntimeError("Processed payment event has no shipment.")
            return self._to_response(existing)

        existing = await self._get_by_order(event.order_id)
        if existing is not None:
            self._session.add(
                ProcessedPaymentEvent(
                    event_id=event.event_id,
                    order_id=event.order_id,
                    payment_id=event.payment_id,
                )
            )
            try:
                await self._session.commit()
            except IntegrityError:
                await self._session.rollback()
                existing = await self._get_by_order(event.order_id)
                if existing is None:
                    raise
            return self._to_response(existing)

        paid_at = event.paid_at.astimezone(UTC)
        shipment = Shipment(
            id=uuid.uuid4(),
            order_id=event.order_id,
            user_id=event.user_id,
            order_number=event.order_number,
            payment_id=event.payment_id,
            tracking_number=_new_tracking_number(),
            status="Processing",
            currency=event.currency,
            subtotal=event.subtotal,
            shipping_address=event.shipping_address.model_dump(),
            estimated_delivery_at=paid_at
            + timedelta(days=settings.estimated_delivery_days),
            status_events=[
                ShipmentStatusEvent(
                    status="Processing",
                    note="Shipment created after payment confirmation.",
                )
            ],
        )
        self._session.add(shipment)
        self._session.add(
            ProcessedPaymentEvent(
                event_id=event.event_id,
                order_id=event.order_id,
                payment_id=event.payment_id,
            )
        )
        self._enqueue_shipment_event(shipment, "shipment.created.v1")
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            processed = await self._session.get(
                ProcessedPaymentEvent,
                event.event_id,
            )
            existing = await self._get_by_order(event.order_id)
            if processed is not None or existing is not None:
                if existing is None:
                    raise RuntimeError("Processed payment event has no shipment.")
                return self._to_response(existing)
            raise
        return self._to_response(shipment)

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> ShipmentPage:
        total = await self._session.scalar(
            select(func.count())
            .select_from(Shipment)
            .where(Shipment.user_id == user_id)
        )
        result = await self._session.scalars(
            self._shipment_query()
            .where(Shipment.user_id == user_id)
            .order_by(Shipment.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return ShipmentPage(
            items=[self._to_response(shipment) for shipment in result.all()],
            total=total or 0,
            offset=offset,
            limit=limit,
        )

    async def list_for_admin(
        self,
        *,
        query: str | None,
        shipment_status: str | None,
        offset: int,
        limit: int,
    ) -> ShipmentPage:
        statement = self._shipment_query()
        filters = []
        if shipment_status:
            filters.append(Shipment.status == shipment_status)
        if query:
            pattern = f"%{query.strip()}%"
            filters.append(
                or_(
                    Shipment.order_number.ilike(pattern),
                    Shipment.tracking_number.ilike(pattern),
                    cast(Shipment.user_id, String).ilike(pattern),
                )
            )
        if filters:
            statement = statement.where(*filters)
        count_statement = select(Shipment.id)
        if filters:
            count_statement = count_statement.where(*filters)
        total = await self._session.scalar(
            select(func.count()).select_from(count_statement.subquery())
        )
        shipments = await self._session.scalars(
            statement.order_by(Shipment.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return ShipmentPage(
            items=[self._to_response(shipment) for shipment in shipments.all()],
            total=total or 0,
            offset=offset,
            limit=limit,
        )

    async def get_for_user(
        self,
        user_id: uuid.UUID,
        shipment_id: uuid.UUID,
    ) -> ShipmentResponse:
        shipment = await self._session.scalar(
            self._shipment_query().where(
                Shipment.id == shipment_id,
                Shipment.user_id == user_id,
            )
        )
        if shipment is None:
            raise _shipment_not_found()
        return self._to_response(shipment)

    async def get_for_order(
        self,
        user_id: uuid.UUID,
        order_id: uuid.UUID,
    ) -> ShipmentResponse:
        shipment = await self._session.scalar(
            self._shipment_query().where(
                Shipment.order_id == order_id,
                Shipment.user_id == user_id,
            )
        )
        if shipment is None:
            raise _shipment_not_found()
        return self._to_response(shipment)

    async def track_for_user(
        self,
        user_id: uuid.UUID,
        tracking_number: str,
    ) -> ShipmentResponse:
        shipment = await self._session.scalar(
            self._shipment_query().where(
                Shipment.tracking_number == tracking_number,
                Shipment.user_id == user_id,
            )
        )
        if shipment is None:
            raise _shipment_not_found()
        return self._to_response(shipment)

    async def update_status(
        self,
        shipment_id: uuid.UUID,
        request: ShipmentStatusUpdate,
        actor_user_id: uuid.UUID | None = None,
    ) -> ShipmentResponse:
        shipment = await self._session.scalar(
            self._shipment_query(lock=True).where(Shipment.id == shipment_id)
        )
        if shipment is None:
            raise _shipment_not_found()
        if request.status == shipment.status:
            return self._to_response(shipment)
        previous_status = shipment.status
        allowed = STATUS_TRANSITIONS[shipment.status]
        if request.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Shipment status cannot move from {shipment.status} "
                    f"to {request.status}."
                ),
            )
        now = datetime.now(UTC)
        shipment.status = request.status
        shipment.updated_at = now
        shipment.status_events.append(
            ShipmentStatusEvent(
                status=request.status,
                note=request.note or f"Shipment status updated to {request.status}.",
                created_at=now,
            )
        )
        self._enqueue_shipment_event(
            shipment,
            "shipment.status_changed.v1",
            note=request.note or f"Shipment status updated to {request.status}.",
        )
        if actor_user_id is not None:
            self._session.add(
                AdminAuditLog(
                    actor_id=actor_user_id,
                    action="shipment.status_updated",
                    entity_type="shipment",
                    entity_id=shipment.id,
                    details={"from": previous_status, "to": request.status},
                )
            )
        await self._session.flush()
        return self._to_response(shipment)

    def _enqueue_shipment_event(
        self,
        shipment: Shipment,
        event_type: str,
        *,
        note: str | None = None,
    ) -> None:
        event_id = uuid.uuid4()
        occurred_at = datetime.now(UTC)
        payload = {
            "event_id": str(event_id),
            "event_type": event_type,
            "user_id": str(shipment.user_id),
            "shipment_id": str(shipment.id),
            "order_id": str(shipment.order_id),
            "order_number": shipment.order_number,
            "tracking_number": shipment.tracking_number,
            "status": shipment.status,
            "estimated_delivery_at": shipment.estimated_delivery_at.isoformat(),
            "currency": shipment.currency,
            "subtotal": str(shipment.subtotal),
            "shipping_address": {
                "city": shipment.shipping_address.get("city"),
                "state": shipment.shipping_address.get("state"),
            },
            "occurred_at": occurred_at.isoformat(),
        }
        if note is not None:
            payload["note"] = note
        suffix = "created" if event_type == "shipment.created.v1" else shipment.status
        self._session.add(
            DeliveryOutboxEvent(
                id=event_id,
                event_key=f"shipment:{shipment.id}:{suffix}",
                event_type=event_type,
                payload=payload,
            )
        )

    async def _get_by_order(self, order_id: uuid.UUID) -> Shipment | None:
        return await self._session.scalar(
            self._shipment_query().where(Shipment.order_id == order_id)
        )

    @staticmethod
    def _shipment_query(*, lock: bool = False):
        query = select(Shipment).options(selectinload(Shipment.status_events))
        if lock:
            query = query.with_for_update()
        return query

    @staticmethod
    def _to_response(shipment: Shipment) -> ShipmentResponse:
        return ShipmentResponse.model_validate(shipment, from_attributes=True)


def _new_tracking_number() -> str:
    date_part = datetime.now(UTC).strftime("%y%m%d")
    return f"FORME-{date_part}-{secrets.token_hex(4).upper()}"


def _shipment_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Shipment was not found.",
    )
