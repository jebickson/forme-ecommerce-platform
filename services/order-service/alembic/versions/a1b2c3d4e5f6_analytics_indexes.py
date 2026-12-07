"""Add covering date/status index for admin reporting."""
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "9c0d1e2f3041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_orders_created_status", "orders", ["created_at", "status"])


def downgrade() -> None:
    op.drop_index("ix_orders_created_status", table_name="orders")
