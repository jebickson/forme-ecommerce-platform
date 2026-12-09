"""Complete catalog visibility schema on databases with the original search revision."""

from alembic import op

revision = "091a2b3c4d5e"
down_revision = "f8091a2b3c4d"


def upgrade() -> None:
    # Existing catalog rows were visible before these flags were introduced.
    op.execute("""
        ALTER TABLE products
            ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true,
            ADD COLUMN IF NOT EXISTS is_published boolean NOT NULL DEFAULT true
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_products_visibility ON products (is_active, is_published)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_products_price ON products (price)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_products_stock_quantity ON products (stock_quantity)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_products_compare_at_price ON products (compare_at_price)")


def downgrade() -> None:
    # The preceding code already expects these fields. Preserve visibility settings.
    pass
