"""add independent email delivery tracking

Revision ID: 2b3c4d5e6f70
Revises: 1a2b3c4d5e6f
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2b3c4d5e6f70"
down_revision: str | Sequence[str] | None = "1a2b3c4d5e6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "email_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("notification_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_email", sa.String(length=320), nullable=False),
        sa.Column("recipient_key", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("provider_message_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("error_details", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "channel IN ('smtp', 'resend')",
            name="ck_email_deliveries_channel",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'accepted', 'retrying', "
            "'failed', 'disabled', 'suppressed')",
            name="ck_email_deliveries_status",
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["notifications.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_id",
            "recipient_key",
            "channel",
            name="uq_email_deliveries_event_recipient_channel",
        ),
    )
    op.create_index(
        "ix_email_deliveries_notification_id",
        "email_deliveries",
        ["notification_id"],
    )
    op.create_index(
        "ix_email_deliveries_user_id",
        "email_deliveries",
        ["user_id"],
    )
    op.create_index(
        "ix_email_deliveries_event_id",
        "email_deliveries",
        ["event_id"],
    )
    op.create_index(
        "ix_email_deliveries_status_next_attempt_at",
        "email_deliveries",
        ["status", "next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_email_deliveries_status_next_attempt_at",
        table_name="email_deliveries",
    )
    op.drop_index("ix_email_deliveries_event_id", table_name="email_deliveries")
    op.drop_index("ix_email_deliveries_user_id", table_name="email_deliveries")
    op.drop_index(
        "ix_email_deliveries_notification_id",
        table_name="email_deliveries",
    )
    op.drop_table("email_deliveries")
