"""Add full-text search, search analytics and sale/category metadata."""

from alembic import op
import sqlalchemy as sa

revision = "d6e7f8091a2b"
down_revision = "c5d6e7f8091a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column("categories", sa.Column("parent_id", sa.Uuid(), nullable=True))
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])
    op.create_foreign_key("fk_categories_parent_id_categories", "categories", "categories", ["parent_id"], ["id"], ondelete="SET NULL")
    op.add_column("products", sa.Column("compare_at_price", sa.Numeric(10, 2), nullable=True))
    op.add_column("products", sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("products", sa.Column("is_published", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.create_check_constraint("ck_products_compare_at_price_nonnegative", "products", "compare_at_price IS NULL OR compare_at_price >= price")
    op.create_index("ix_products_visibility", "products", ["is_active", "is_published"])
    op.create_index("ix_products_price", "products", ["price"])
    op.create_index("ix_products_stock_quantity", "products", ["stock_quantity"])
    op.create_index("ix_products_compare_at_price", "products", ["compare_at_price"])
    op.execute("CREATE INDEX ix_products_name_trgm ON products USING gin (name gin_trgm_ops)")
    op.execute("CREATE INDEX ix_products_description_trgm ON products USING gin (description gin_trgm_ops)")
    op.execute("CREATE INDEX ix_categories_name_trgm ON categories USING gin (name gin_trgm_ops)")
    op.execute("""CREATE INDEX ix_products_search_vector ON products USING gin (
        to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(description, '') || ' ' || coalesce(sku, '') || ' ' || coalesce(tags::text, '') || ' ' || coalesce(attributes::text, ''))
    )""")
    op.create_table(
        "search_synonyms",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("term", sa.String(120), nullable=False, unique=True),
        sa.Column("synonyms", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "search_promotions",
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "search_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("normalized_query", sa.String(200), nullable=False),
        sa.Column("event_type", sa.String(16), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("event_type IN ('search', 'click', 'conversion')", name="ck_search_events_type"),
        sa.UniqueConstraint("order_id", name="uq_search_events_order_conversion"),
    )
    op.create_index("ix_search_events_normalized_query", "search_events", ["normalized_query"])
    op.create_index("ix_search_events_user_id", "search_events", ["user_id"])
    op.create_index("ix_search_events_query_created", "search_events", ["normalized_query", "created_at"])
    op.create_index("ix_search_events_type_created", "search_events", ["event_type", "created_at"])


def downgrade() -> None:
    op.drop_table("search_events")
    op.drop_table("search_promotions")
    op.drop_table("search_synonyms")
    op.execute("DROP INDEX IF EXISTS ix_products_search_vector")
    op.execute("DROP INDEX IF EXISTS ix_products_description_trgm")
    op.execute("DROP INDEX IF EXISTS ix_products_name_trgm")
    op.execute("DROP INDEX IF EXISTS ix_categories_name_trgm")
    op.drop_constraint("ck_products_compare_at_price_nonnegative", "products", type_="check")
    op.drop_index("ix_products_visibility", table_name="products")
    op.drop_index("ix_products_compare_at_price", table_name="products")
    op.drop_index("ix_products_stock_quantity", table_name="products")
    op.drop_index("ix_products_price", table_name="products")
    op.drop_column("products", "is_published")
    op.drop_column("products", "is_active")
    op.drop_column("products", "compare_at_price")
    op.drop_constraint("fk_categories_parent_id_categories", "categories", type_="foreignkey")
    op.drop_index("ix_categories_parent_id", table_name="categories")
    op.drop_column("categories", "parent_id")
