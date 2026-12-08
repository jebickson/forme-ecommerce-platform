"""Add inventory thresholds, stock movements and reservation sale timestamps."""

import sqlalchemy as sa
from alembic import op

revision = "e7f8091a2b3c"
down_revision = "d6e7f8091a2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("low_stock_threshold", sa.Integer(), server_default="5", nullable=False))
    op.create_check_constraint("ck_products_low_stock_threshold", "products", "low_stock_threshold >= 0")
    op.add_column("inventory_reservations", sa.Column("committed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_reservation_status_expiry", "inventory_reservations", ["status", "expires_at"])
    op.create_index("ix_reservation_product_status_commit", "inventory_reservations", ["product_id", "status", "committed_at"])
    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("quantity_before", sa.Integer(), nullable=False),
        sa.Column("quantity_after", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("request_id", sa.Uuid()),
        sa.Column("reservation_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("product_id", "request_id", name="uq_inventory_movements_product_request"),
        sa.CheckConstraint("quantity_before >= 0 AND quantity_after >= 0", name="ck_inventory_movement_quantities"),
    )
    op.create_index("ix_inventory_movements_product_created", "inventory_movements", ["product_id", "created_at"])
    op.execute("""
        INSERT INTO inventory_movements
            (id, product_id, kind, quantity_before, quantity_after, quantity, reason)
        SELECT gen_random_uuid(), id, 'opening_balance', 0, stock_quantity, stock_quantity,
            'Available stock when movement tracking began'
        FROM products
    """)


def downgrade() -> None:
    op.drop_index("ix_inventory_movements_product_created", table_name="inventory_movements")
    op.drop_table("inventory_movements")
    op.drop_index("ix_reservation_product_status_commit", table_name="inventory_reservations")
    op.drop_index("ix_reservation_status_expiry", table_name="inventory_reservations")
    op.drop_column("inventory_reservations", "committed_at")
    op.drop_constraint("ck_products_low_stock_threshold", "products", type_="check")
    op.drop_column("products", "low_stock_threshold")
