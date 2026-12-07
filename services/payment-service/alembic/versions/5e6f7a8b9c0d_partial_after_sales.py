"""Extend the existing after-sales workflow."""
from alembic import op
import sqlalchemy as sa

revision = "5e6f7a8b9c0d"
down_revision = "4d5e6f7a8b9c"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payment_attempts", sa.Column("managed_refund_amount_paise", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("payment_attempts", "managed_refund_amount_paise")
