import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN
from typing import Literal

import httpx
from shop_resilience import ResilientClient
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import DownstreamError, OrderClients
from app.config import settings
from app.models import AfterSalesCase, Order, OrderOutboxEvent
from app.services.orders import OrderService

logger = logging.getLogger(__name__)

CancellationReason = Literal["changed_mind", "wrong_address", "ordered_by_mistake", "other"]
ReturnReason = Literal["damaged", "wrong_item", "not_as_described", "changed_mind", "other"]


class CancellationRequest(BaseModel):
    reason: CancellationReason


class ReturnItem(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(strict=True, ge=1, le=10000)


class ReturnRequest(BaseModel):
    reason: ReturnReason
    description: str | None = Field(default=None, max_length=1000)
    items: list[ReturnItem] | None = Field(default=None, min_length=1, max_length=100)


class AdminAction(BaseModel):
    action: Literal["approve", "reject", "receive", "receive_without_restock", "refund"]
    note: str = Field(min_length=1, max_length=500)
    amount_paise: int | None = Field(default=None, strict=True, ge=100)

    @field_validator("note", mode="before")
    @classmethod
    def trim_note(cls, value):
        return value.strip() if isinstance(value, str) else value


class AfterSalesService:
    def __init__(self, session: AsyncSession, clients: OrderClients) -> None:
        self.session = session
        self.orders = OrderService(session, clients)
        self.clients = clients

    async def get_order(self, order_id: uuid.UUID, user_id: uuid.UUID | None = None, *, lock=False):
        query = self.orders._order_query(lock=lock).where(Order.id == order_id)
        if user_id is not None:
            query = query.where(Order.user_id == user_id)
        order = await self.session.scalar(query.execution_options(populate_existing=True))
        if order is None:
            raise HTTPException(status_code=404, detail="Order was not found.")
        return order

    async def request(
        self, order_id: uuid.UUID, user_id: uuid.UUID, kind: str, reason: str,
        details: ReturnRequest | None = None,
    ):
        order = await self.get_order(order_id, user_id, lock=True)
        case = await self.session.scalar(
            select(AfterSalesCase).where(
                AfterSalesCase.order_id == order_id, AfterSalesCase.kind == kind,
            )
        )
        if case is not None:
            if details and details.items and self.return_lines(order, details.items) != case.return_items:
                raise HTTPException(409, "A return request already exists for this order.")
            return await self.view(case, order)
        lines = None
        if kind == "return":
            shipment = await self.shipment_details(order) if order.status == "paid" else None
            if not shipment or shipment.get("status") != "Delivered":
                raise HTTPException(status_code=409, detail="Returns can be requested after delivery.")
            deadline = self.return_deadline(shipment)
            if deadline is None:
                raise HTTPException(503, "Delivery date could not be verified.")
            if datetime.now(UTC) >= deadline:
                raise HTTPException(409, "The return window for this order has closed.")
            if details and details.items:
                lines = self.return_lines(order, details.items)
        elif order.status not in {"paid", "pending_payment", "reservation_pending", "cancellation_pending"}:
            raise HTTPException(status_code=409, detail="This order cannot be cancelled.")
        elif order.status == "paid" and await self.shipment(order) not in {"Processing", "Packed", "Cancelled"}:
            raise HTTPException(status_code=409, detail="Only orders awaiting dispatch can be cancelled.")

        now = datetime.now(UTC)
        case = AfterSalesCase(
            order_id=order.id, kind=kind,
            status="requested" if kind == "return" else "cancelling",
            reason=reason, created_at=now, updated_at=now, audit=[],
            description=(details.description.strip() or None) if details and details.description else None,
            return_items=lines,
        )
        self.session.add(case)
        await self.session.flush()
        self.audit(case, "requested", user_id)
        if kind == "return":
            self.event(case, order, "return.requested.v1")
        await self.session.commit()
        if kind == "cancellation":
            await self.advance(case.id)
        return await self.view(case, order)

    @staticmethod
    def return_lines(order: Order, requested: list[ReturnItem]) -> list[dict]:
        purchased = {item.product_id: item for item in order.items}
        quantities = {item.product_id: item.quantity for item in requested}
        if len(quantities) != len(requested) or any(
            product not in purchased or quantity > purchased[product].quantity
            for product, quantity in quantities.items()
        ):
            raise HTTPException(422, "Select each purchased product once and enter a quantity within the order.")
        return [{"product_id": str(product), "product_name": purchased[product].product_name, "quantity": quantity}
                for product, quantity in sorted(quantities.items())]

    @staticmethod
    def refund_limit(case: AfterSalesCase, order: Order) -> int:
        captured = int(order.subtotal * 100)
        if not case.return_items:
            return captured
        quantities = {line["product_id"]: line["quantity"] for line in case.return_items}
        original = sum(item.unit_price * item.quantity for item in order.items)
        selected = sum(item.unit_price * quantities.get(str(item.product_id), 0) for item in order.items)
        if not original:
            return 0
        return int((captured * selected / original).to_integral_value(rounding=ROUND_DOWN))

    async def for_customer(self, order_id: uuid.UUID, user_id: uuid.UUID):
        order = await self.get_order(order_id, user_id)
        cases = (await self.session.scalars(
            select(AfterSalesCase).where(AfterSalesCase.order_id == order.id)
            .order_by(AfterSalesCase.created_at)
        )).all()
        refunds, available = await self.refunds(cases)
        return [self.serialize(case, order, refunds.get(case.id), available) for case in cases]

    async def for_admin(self, offset: int, limit: int, query: str | None, status: str | None):
        filters = []
        if query:
            pattern = f"%{query.strip()}%"
            filters.append(or_(Order.order_number.ilike(pattern), cast(Order.id, String).ilike(pattern)))
        if status:
            filters.append(AfterSalesCase.status == status)
        total = await self.session.scalar(
            select(func.count()).select_from(AfterSalesCase)
            .join(Order, Order.id == AfterSalesCase.order_id).where(*filters)
        )
        rows = (await self.session.execute(
            select(AfterSalesCase, Order).join(Order, Order.id == AfterSalesCase.order_id)
            .where(*filters).order_by(AfterSalesCase.created_at.desc(), AfterSalesCase.id)
            .offset(offset).limit(limit)
        )).all()
        refunds, available = await self.refunds([case for case, _ in rows])
        return {
            "items": [self.serialize(case, order, refunds.get(case.id), available, admin=True)
                      for case, order in rows],
            "total": total or 0, "offset": offset, "limit": limit,
        }

    async def act(self, case_id: uuid.UUID, actor: uuid.UUID, action: AdminAction):
        case = await self.lock_case(case_id)
        order = await self.get_order(case.order_id)
        next_state = {
            "approve": "approved", "reject": "rejected",
            "receive": "restocking", "receive_without_restock": "received",
        }
        if action.action == "refund":
            if not order.payment_reference or case.status not in {"cancelled", "received"}:
                raise HTTPException(status_code=409, detail="Refunds require a paid cancellation or a received return.")
            limit = self.refund_limit(case, order)
            amount = action.amount_paise if action.amount_paise is not None else limit
            if amount < 100 or amount > limit:
                raise HTTPException(409, "The refund must be at least ₹1 and cannot exceed the eligible captured amount.")
            if case.refund_authorized and (case.refund_amount_paise or limit) != amount:
                raise HTTPException(409, "This case already has a different authorized refund amount.")
            if not case.refund_authorized:
                case.refund_authorized = True
                case.refund_amount_paise = amount
                self.audit(case, "refund_authorized", actor, action.note)
        else:
            expected = "approved" if action.action.startswith("receive") else "requested"
            if case.kind == "return":
                already_applied = case.status == next_state[action.action]
                if action.action == "receive" and case.status == "received":
                    already_applied = any(entry["action"] == "receive" for entry in case.audit)
                if already_applied:
                    return await self.view(case, order, admin=True)
            if case.kind != "return" or case.status != expected:
                raise HTTPException(status_code=409, detail="This return cannot make that transition.")
            case.status = next_state[action.action]
            self.audit(case, action.action, actor, action.note)
            if action.action in {"approve", "reject"}:
                case.decision_note = action.note
                self.event(case, order, f"return.{case.status}.v1")
        await self.session.commit()
        if action.action in {"receive", "refund"}:
            await self.advance(case.id)
        return await self.view(case, order, admin=True)

    async def lock_case(self, case_id: uuid.UUID) -> AfterSalesCase:
        case = await self.session.scalar(
            select(AfterSalesCase).where(AfterSalesCase.id == case_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        if case is None:
            raise HTTPException(status_code=404, detail="Cancellation or return request was not found.")
        return case

    async def advance(self, case_id: uuid.UUID) -> None:
        case = await self.lock_case(case_id)
        order_id = case.order_id
        order = await self.get_order(order_id, lock=True)
        try:
            if case.status == "cancelling":
                if order.payment_reference:
                    try:
                        await self.call(
                            settings.delivery_service_url, "POST",
                            f"/internal/orders/{order.id}/cancel-shipment",
                            headers={"X-Order-Delivery-Token": settings.order_delivery_token},
                            params={"user_id": str(order.user_id)},
                        )
                    except HTTPException as error:
                        if error.status_code != 409:
                            raise
                        case.status = "rejected"
                        case.decision_note = "The shipment is already in transit and cannot be cancelled."
                        self.audit(case, "cancellation_rejected")
                        await self.session.commit()
                        return
                    await self.restock(order.id)
                    self.orders._set_status(order, "cancelled", "Cancelled before dispatch; stock restored.")
                else:
                    # The existing cancellation flow commits its own progress and releases only reserved stock.
                    result = await self.orders.cancel_for_user(order.user_id, order.id, case.reason)
                    case = await self.lock_case(case_id)
                    if case.status != "cancelling":
                        await self.session.commit()
                        return
                    if result.status != "cancelled":
                        case.status = "rejected"
                        case.decision_note = "The order reservation expired."
                        self.audit(case, "cancellation_rejected")
                        await self.session.commit()
                        return
                case.status = "cancelled"
                self.audit(case, "cancelled")
            elif case.status == "restocking":
                if case.return_items:
                    await self.call(
                        settings.product_service_url, "POST",
                        f"/internal/inventory/reservations/{order.id}/return",
                        headers={"X-Service-Token": settings.order_to_product_token or settings.internal_service_token},
                        json={"case_id": str(case.id), "items": [
                            {"product_id": line["product_id"], "quantity": line["quantity"]}
                            for line in case.return_items
                        ]},
                    )
                else:
                    await self.restock(order.id)
                case.status = "received"
                self.audit(case, "stock_restored")
            elif case.refund_authorized and not case.refund_dispatched:
                await self.call(
                    settings.payment_service_url, "POST", "/internal/refunds",
                    headers={"X-Order-Refund-Token": settings.order_refund_token},
                    json={
                        "case_id": str(case.id), "order_id": str(order.id), "user_id": str(order.user_id),
                        "amount_paise": case.refund_amount_paise or self.refund_limit(case, order),
                        "order_number": order.order_number,
                        "payment_reference": order.payment_reference,
                    },
                )
                case.refund_dispatched = True
                self.audit(case, "refund_dispatched")
            await self.session.commit()
        except (HTTPException, DownstreamError) as error:
            await self.session.rollback()
            logger.warning("After-sales case %s will retry after a downstream error: %s",
                           case_id, getattr(error, "status_code", 503))
            # Restore only this case after the rollback invalidates ORM state.
            case = await self.lock_case(case_id)
            case.updated_at = datetime.now(UTC)
            await self.get_order(order_id)
            await self.session.commit()

    async def restock(self, order_id: uuid.UUID) -> None:
        result = await self.clients.products.release(order_id, "restocked")
        if result != "released":
            raise DownstreamError("Committed inventory could not be restored yet.", status_code=409)

    async def shipment(self, order: Order) -> str | None:
        shipment = await self.shipment_details(order)
        return shipment.get("status") if shipment else None

    async def shipment_details(self, order: Order) -> dict | None:
        try:
            shipment = await self.call(
                settings.delivery_service_url, "GET", f"/internal/orders/{order.id}/shipment",
                headers={"X-Order-Delivery-Token": settings.order_delivery_token},
                params={"user_id": str(order.user_id)},
            )
        except HTTPException as error:
            if error.status_code == 404:
                return None
            raise
        return shipment

    @staticmethod
    def return_deadline(shipment: dict) -> datetime | None:
        dates = []
        for event in shipment.get("status_history", []):
            if event.get("status") != "Delivered":
                continue
            try:
                value = datetime.fromisoformat(event["created_at"])
                dates.append(value if value.tzinfo else value.replace(tzinfo=UTC))
            except (KeyError, TypeError, ValueError):
                continue
        return min(dates) + timedelta(days=settings.return_window_days) if dates else None

    @staticmethod
    async def call(base: str, method: str, path: str, **kwargs):
        dependency = {
            settings.delivery_service_url: "delivery-service",
            settings.product_service_url: "product-service",
            settings.payment_service_url: "payment-service",
        }[base]
        try:
            async with ResilientClient(dependency=dependency, timeout=5) as client:
                response = await client.request(method, base.rstrip("/") + path, **kwargs)
            if response.is_success:
                return response.json()
            code = response.status_code if response.status_code in {404, 409} else 503
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(status_code=503, detail="An after-sales service is temporarily unavailable.") from error
        raise HTTPException(status_code=code, detail="The after-sales operation could not be confirmed.")

    async def refunds(self, cases):
        ids = [str(case.id) for case in cases if case.refund_authorized]
        if not ids:
            return {}, True
        try:
            rows = await self.call(
                settings.payment_service_url, "GET", "/internal/refunds",
                headers={"X-Order-Refund-Token": settings.order_refund_token},
                params={"case_id": ids},
            )
            return {uuid.UUID(row["case_id"]): row for row in rows}, True
        except HTTPException:
            return {}, False

    async def view(self, case: AfterSalesCase, order: Order, *, admin=False):
        refunds, available = await self.refunds([case])
        return self.serialize(case, order, refunds.get(case.id), available, admin=admin)

    @staticmethod
    def serialize(case, order, refund, available, *, admin=False):
        result = {
            "id": case.id, "kind": case.kind, "status": case.status,
            "order_id": order.id, "order_number": order.order_number,
            "reason": case.reason, "decision_note": case.decision_note,
            "description": case.description, "return_items": case.return_items,
            "created_at": case.created_at, "updated_at": case.updated_at,
            "refund_eligible": bool(order.payment_reference) and case.status in {"cancelled", "received"}
                               and AfterSalesService.refund_limit(case, order) >= 100,
            "refund_limit_paise": AfterSalesService.refund_limit(case, order),
            "payment_reference": order.payment_reference,
            "captured_amount_paise": int(order.subtotal * 100) if order.payment_reference else None,
            "refund": refund or ({"status": "queued", "amount_paise": case.refund_amount_paise or AfterSalesService.refund_limit(case, order)}
                                 if case.refund_authorized and available else None),
            "refund_status_available": available,
            "timeline": [{"action": row["action"], "occurred_at": row["occurred_at"]} for row in case.audit],
        }
        if admin:
            result["audit"] = case.audit
        return result

    @staticmethod
    def audit(case, action, actor=None, note=None):
        now = datetime.now(UTC)
        case.updated_at = now
        case.audit = [*case.audit, {
            "action": action, "actor_id": str(actor) if actor else None,
            "note": note, "occurred_at": now.isoformat(),
        }]

    def event(self, case, order, event_type):
        event_id = uuid.uuid4()
        self.session.add(OrderOutboxEvent(
            id=event_id, event_type=event_type, event_key=f"case:{case.id}:{event_type}",
            payload={
                "event_id": str(event_id), "event_type": event_type,
                "user_id": str(order.user_id), "order_id": str(order.id),
                "order_number": order.order_number, "status": case.status,
                "note": case.decision_note, "occurred_at": datetime.now(UTC).isoformat(),
            },
        ))


async def reconcile_after_sales(session: AsyncSession, clients: OrderClients) -> None:
    ids = (await session.scalars(
        select(AfterSalesCase.id).where(or_(
            AfterSalesCase.status.in_(("cancelling", "restocking")),
            AfterSalesCase.refund_authorized.is_(True) & AfterSalesCase.refund_dispatched.is_(False),
        )).order_by(AfterSalesCase.updated_at).limit(20)
    )).all()
    for case_id in ids:
        await AfterSalesService(session, clients).advance(case_id)
