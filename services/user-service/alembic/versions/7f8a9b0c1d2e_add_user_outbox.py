"""add transactional user event outbox

Revision ID: 7f8a9b0c1d2e
Revises: 6e9314e0b6ec
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7f8a9b0c1d2e"
down_revision: str | Sequence[str] | None = "6e9314e0b6ec"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_key", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_key", name="uq_user_outbox_event_key"),
    )
    op.create_index(
        "ix_user_outbox_pending",
        "user_outbox_events",
        ["published_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_outbox_pending", table_name="user_outbox_events")
    op.drop_table("user_outbox_events")
