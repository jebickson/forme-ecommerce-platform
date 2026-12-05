"""record captured order payments

Revision ID: 2b3c4d5e6f7a
Revises: 1a2b3c4d5e6f
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2b3c4d5e6f7a"
down_revision: str | Sequence[str] | None = "1a2b3c4d5e6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('reservation_pending', 'pending_payment', "
        "'cancellation_pending', 'expiry_pending', 'cancelled', "
        "'expired', 'reservation_failed', 'paid')",
    )
    op.add_column("orders", sa.Column("payment_reference", sa.String(64)))
    op.create_unique_constraint(
        "uq_orders_payment_reference",
        "orders",
        ["payment_reference"],
    )


def downgrade() -> None:
    op.execute("UPDATE orders SET status = 'pending_payment' WHERE status = 'paid'")
    op.drop_constraint("uq_orders_payment_reference", "orders", type_="unique")
    op.drop_column("orders", "payment_reference")
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('reservation_pending', 'pending_payment', "
        "'cancellation_pending', 'expiry_pending', 'cancelled', "
        "'expired', 'reservation_failed')",
    )
