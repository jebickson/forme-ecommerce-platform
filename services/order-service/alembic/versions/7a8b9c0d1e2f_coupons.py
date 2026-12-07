"""Add coupons and immutable order discount snapshots."""
import sqlalchemy as sa
from alembic import op

revision = "7a8b9c0d1e2f"
down_revision = "6f7a8b9c0d1e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "coupons",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.Column("minimum", sa.Numeric(12, 2), nullable=False),
        sa.Column("maximum_discount", sa.Numeric(12, 2)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("first_order", sa.Boolean(), nullable=False),
        sa.Column("customer_limit", sa.Integer(), nullable=False),
        sa.Column("usage_limit", sa.Integer()),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.add_column("orders", sa.Column("coupon_id", sa.Uuid(), sa.ForeignKey("coupons.id")))
    op.add_column("orders", sa.Column("coupon_code", sa.String(32)))
    op.add_column("orders", sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False, server_default="0"))
    op.create_index("ix_orders_coupon_customer", "orders", ["coupon_id", "user_id"])


def downgrade():
    op.drop_index("ix_orders_coupon_customer", table_name="orders")
    for name in ("discount_amount", "coupon_code", "coupon_id"):
        op.drop_column("orders", name)
    op.drop_table("coupons")
