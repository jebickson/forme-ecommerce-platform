from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import InventoryMovement, Product


async def record_stock_movement(
    session: AsyncSession,
    product: Product,
    before: int,
    kind: str,
    reason: str,
    *,
    quantity: int | None = None,
    actor_id: UUID | None = None,
    request_id: UUID | None = None,
    reservation_id: UUID | None = None,
    previous_threshold: int | None = None,
) -> InventoryMovement:
    movement = InventoryMovement(
        product_id=product.id,
        kind=kind,
        quantity_before=before,
        quantity_after=product.stock_quantity,
        quantity=abs(product.stock_quantity - before) if quantity is None else quantity,
        reason=reason,
        actor_id=actor_id,
        request_id=request_id,
        reservation_id=reservation_id,
    )
    session.add(movement)
    if before != product.stock_quantity or previous_threshold is not None:
        from app.stock_alerts import queue_stock_alerts

        await queue_stock_alerts(session, product, before, previous_threshold=previous_threshold)
    return movement
