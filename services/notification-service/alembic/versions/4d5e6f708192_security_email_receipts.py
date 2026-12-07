"""Deduplicate security emails without storing their contents."""

import sqlalchemy as sa
from alembic import op

revision = "4d5e6f708192"
down_revision = "3c4d5e6f7081"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("security_email_receipts", sa.Column("event_id", sa.Uuid(), primary_key=True))


def downgrade() -> None:
    op.drop_table("security_email_receipts")
