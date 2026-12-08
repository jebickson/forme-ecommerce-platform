"""Persist opt-in back-in-stock subscriptions."""

from alembic import op
import sqlalchemy as sa

revision = "f8091a2b3c4d"
down_revision = "e7f8091a2b3c"


def upgrade() -> None:
    op.create_table(
        "stock_subscriptions",
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("subscribed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("inactive_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_stock_subscriptions_pending", "stock_subscriptions", ["product_id"],
                    postgresql_where=sa.text("inactive_at IS NULL"))


def downgrade() -> None:
    op.drop_table("stock_subscriptions")
