"""Persist the cart version used by a resumable checkout."""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f607"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("checkout_cart_version", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "checkout_cart_version")
