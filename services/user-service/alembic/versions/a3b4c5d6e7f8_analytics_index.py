"""Add index for customer registration analytics windows."""
from alembic import op

revision = "a3b4c5d6e7f8"
down_revision = "9b0c1d2e3f40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_users_created_at", "users", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_users_created_at", table_name="users")
