"""allow committed inventory reservations

Revision ID: 3c4d5e6f7a8b
Revises: 2b3c4d5e6f7a
Create Date: 2026-12-05
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3c4d5e6f7a8b"
down_revision: str | Sequence[str] | None = "2b3c4d5e6f7a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_inventory_reservations_status",
        "inventory_reservations",
        type_="check",
    )
    op.create_check_constraint(
        "ck_inventory_reservations_status",
        "inventory_reservations",
        "status IN ('reserved', 'released', 'expired', 'committed')",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE inventory_reservations SET status = 'released' "
        "WHERE status = 'committed'"
    )
    op.drop_constraint(
        "ck_inventory_reservations_status",
        "inventory_reservations",
        type_="check",
    )
    op.create_check_constraint(
        "ck_inventory_reservations_status",
        "inventory_reservations",
        "status IN ('reserved', 'released', 'expired')",
    )
