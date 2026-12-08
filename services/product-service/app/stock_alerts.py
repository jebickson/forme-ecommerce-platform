from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Uuid, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, Product
from app.review_models import ReviewOutboxEvent


class StockSubscription(Base):
    __tablename__ = "stock_subscriptions"
    __table_args__ = (
        Index("ix_stock_subscriptions_pending", "product_id", postgresql_where=text("inactive_at IS NULL")),
    )

    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    subscribed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    inactive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


async def queue_stock_alerts(
    session: AsyncSession,
    product: Product,
    previous_stock: int,
    *,
    previous_threshold: int | None = None,
) -> None:
    """Called once per mutation while the transaction holds the product row lock."""
    if not product.is_active or not product.is_published:
        return
    available = product.stock_quantity
    threshold = product.low_stock_threshold
    previous_threshold = threshold if previous_threshold is None else previous_threshold
    now = datetime.now(UTC)

    def enqueue(kind: str, user: UUID | None = None) -> None:
        event_id = uuid4()
        event_type = f"inventory.product.{kind}.v1"
        payload = {
            "event_id": str(event_id),
            "event_type": event_type,
            "occurred_at": now.isoformat(),
            "product_id": str(product.id),
            "product_name": product.name,
            "available_quantity": available,
        }
        if user is not None:
            payload["user_id"] = str(user)
        session.add(ReviewOutboxEvent(id=event_id, event_type=event_type, payload=payload))

    if previous_stock > 0 and available == 0:
        enqueue("out_of_stock")
    elif available > 0 and available <= threshold and previous_stock > previous_threshold:
        enqueue("low_stock")

    if previous_stock == 0 and available > 0:
        subscriptions = await session.scalars(
            select(StockSubscription).where(
                StockSubscription.product_id == product.id,
                StockSubscription.inactive_at.is_(None),
            )
        )
        for subscription in subscriptions:
            enqueue("back_in_stock", subscription.user_id)
            subscription.inactive_at = now
