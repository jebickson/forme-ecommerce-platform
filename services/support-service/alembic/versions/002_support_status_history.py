from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "002_support_status_history"
down_revision = "001_support_system"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "support_status_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("note", sa.String(length=240), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_support_status_ticket_created", "support_status_events", ["ticket_id", "created_at"])

def downgrade():
    op.drop_index("ix_support_status_ticket_created", table_name="support_status_events")
    op.drop_table("support_status_events")
