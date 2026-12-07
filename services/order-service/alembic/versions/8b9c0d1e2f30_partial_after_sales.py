"""Extend the existing after-sales workflow."""
from alembic import op
import sqlalchemy as sa

revision = "8b9c0d1e2f30"
down_revision = "7a8b9c0d1e2f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("after_sales_cases", sa.Column("description", sa.String(1000), nullable=True))
    op.add_column("after_sales_cases", sa.Column("return_items", sa.JSON(), nullable=True))
    op.add_column("after_sales_cases", sa.Column("refund_amount_paise", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("after_sales_cases", "refund_amount_paise")
    op.drop_column("after_sales_cases", "return_items")
    op.drop_column("after_sales_cases", "description")
