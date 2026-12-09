"""Version public catalog snapshots and index common storefront sorts."""

from alembic import op

revision = "1a2b3c4d5e70"
down_revision = "091a2b3c4d5e"

INDEXES = {
    "ix_products_public_newest": "products (created_at DESC, id) WHERE is_active IS TRUE AND is_published IS TRUE",
    "ix_products_public_category_newest": "products (category_id, created_at DESC, id) WHERE is_active IS TRUE AND is_published IS TRUE",
    "ix_product_reviews_published_rating": "product_reviews (product_id) INCLUDE (rating) WHERE status = 'published'",
}
TABLES = ("products", "categories", "product_reviews")


def upgrade() -> None:
    # The index builds do not block catalog writes.
    with op.get_context().autocommit_block():
        for name, definition in INDEXES.items():
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {definition}")
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("CREATE TABLE catalog_revisions (source text PRIMARY KEY, revision bigint NOT NULL)")
    op.execute("INSERT INTO catalog_revisions VALUES ('products', 0), ('categories', 0), ('product_reviews', 0)")
    op.execute("""
        CREATE FUNCTION advance_catalog_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE catalog_revisions SET revision = revision + 1 WHERE source = TG_TABLE_NAME;
            RETURN NULL;
        END;
        $$;
    """)
    for table in TABLES:
        op.execute(f"""CREATE TRIGGER refresh_catalog_revision
            AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION advance_catalog_revision()""")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER refresh_catalog_revision ON {table}")
    op.execute("DROP FUNCTION advance_catalog_revision()")
    op.execute("DROP TABLE catalog_revisions")
    with op.get_context().autocommit_block():
        for name in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
