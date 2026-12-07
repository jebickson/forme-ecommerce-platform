"""Add searchable product tags and attributes."""

from alembic import op
import sqlalchemy as sa

revision = "c5d6e7f8091a"
down_revision = "b4c5d6e7f809"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("tags", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("products", sa.Column("attributes", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    op.drop_column("products", "attributes")
    op.drop_column("products", "tags")
