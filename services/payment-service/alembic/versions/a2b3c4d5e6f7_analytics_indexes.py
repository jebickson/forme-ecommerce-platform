"""Add indexes for bounded payment/refund reporting queries."""
from alembic import op

revision = "a2b3c4d5e6f7"
down_revision = "5e6f7a8b9c0d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_payment_attempts_created_status", "payment_attempts", ["created_at", "status"])
    op.create_index("ix_payment_events_type_created", "payment_events", ["event_type", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_payment_events_type_created", table_name="payment_events")
    op.drop_index("ix_payment_attempts_created_status", table_name="payment_attempts")
