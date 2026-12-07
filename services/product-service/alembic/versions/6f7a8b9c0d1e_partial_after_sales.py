"""Extend the existing after-sales workflow."""
from alembic import op
import sqlalchemy as sa

revision = "6f7a8b9c0d1e"
down_revision = "5e6f7a8b9c0d"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("inventory_reservations", sa.Column("return_case_id", sa.Uuid(), nullable=True))
    op.add_column("inventory_reservations", sa.Column("returned_quantity", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("inventory_reservations", "returned_quantity")
    op.drop_column("inventory_reservations", "return_case_id")
