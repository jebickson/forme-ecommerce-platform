"""Track authorized after-sales refunds on payment attempts."""

import sqlalchemy as sa
from alembic import op

revision = "4d5e6f7a8b9c"
down_revision = "3c4d5e6f7a8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payment_attempts", sa.Column("refund_case_id", sa.Uuid(), nullable=True))
    op.add_column("payment_attempts", sa.Column("managed_refund_status", sa.String(20), nullable=True))
    op.add_column("payment_attempts", sa.Column("refund_order_number", sa.String(32), nullable=True))
    op.create_unique_constraint("uq_payment_attempts_refund_case_id", "payment_attempts", ["refund_case_id"])


def downgrade() -> None:
    op.drop_constraint("uq_payment_attempts_refund_case_id", "payment_attempts", type_="unique")
    op.drop_column("payment_attempts", "refund_order_number")
    op.drop_column("payment_attempts", "managed_refund_status")
    op.drop_column("payment_attempts", "refund_case_id")
