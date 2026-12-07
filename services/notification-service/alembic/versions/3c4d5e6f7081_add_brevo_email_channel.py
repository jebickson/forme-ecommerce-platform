"""allow Brevo email delivery tracking

Revision ID: 3c4d5e6f7081
Revises: 2b3c4d5e6f70
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3c4d5e6f7081"
down_revision: str | Sequence[str] | None = "2b3c4d5e6f70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_email_deliveries_channel",
        "email_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        "ck_email_deliveries_channel",
        "email_deliveries",
        "channel IN ('smtp', 'resend', 'brevo')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_email_deliveries_channel",
        "email_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        "ck_email_deliveries_channel",
        "email_deliveries",
        "channel IN ('smtp', 'resend')",
    )
