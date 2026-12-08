from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "001_support_system"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("support_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("reference", sa.String(32), nullable=False, unique=True),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(24), nullable=False), sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True)), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False), sa.Column("assigned_to", postgresql.UUID(as_uuid=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)), sa.Column("satisfaction", sa.Integer),
        sa.Column("satisfaction_comment", sa.String(1000)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_support_tickets_customer_id", "support_tickets", ["customer_id"])
    op.create_index("ix_support_tickets_order_id", "support_tickets", ["order_id"])
    op.create_index("ix_support_tickets_assigned_to", "support_tickets", ["assigned_to"])
    op.create_index("ix_support_tickets_customer_updated", "support_tickets", ["customer_id", "updated_at"])
    op.create_index("ix_support_tickets_status_priority", "support_tickets", ["status", "priority"])
    op.create_table("support_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("author_role", sa.String(16), nullable=False),
        sa.Column("client_message_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("body", sa.Text, nullable=False),
        sa.Column("internal", sa.Boolean, nullable=False), sa.Column("read_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("ticket_id", "author_id", "client_message_id", name="uq_support_message_client_id"))
    op.create_index("ix_support_messages_author_id", "support_messages", ["author_id"])
    op.create_index("ix_support_messages_ticket_created", "support_messages", ["ticket_id", "created_at"])
    op.create_table("support_attachments", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_messages.id", ondelete="CASCADE"), nullable=False), sa.Column("storage_name", sa.String(80), nullable=False, unique=True), sa.Column("filename", sa.String(180), nullable=False), sa.Column("content_type", sa.String(100), nullable=False), sa.Column("size", sa.Integer, nullable=False))
    op.create_index("ix_support_attachments_message_id", "support_attachments", ["message_id"])
    op.create_table("support_read_states", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False), sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("last_read_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.UniqueConstraint("ticket_id", "user_id", name="uq_support_read_state_user_ticket"))
    op.create_table("support_outbox_events", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("event_key", sa.String(128), nullable=False, unique=True), sa.Column("event_type", sa.String(80), nullable=False), sa.Column("payload", sa.JSON, nullable=False), sa.Column("published_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table("support_audit_logs", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False), sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("action", sa.String(32), nullable=False), sa.Column("details", sa.JSON, nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_support_audit_ticket_created", "support_audit_logs", ["ticket_id", "created_at"])

def downgrade():
    op.drop_index("ix_support_audit_ticket_created", table_name="support_audit_logs"); op.drop_table("support_audit_logs"); op.drop_table("support_outbox_events"); op.drop_table("support_read_states"); op.drop_index("ix_support_attachments_message_id", table_name="support_attachments"); op.drop_table("support_attachments"); op.drop_index("ix_support_messages_ticket_created", table_name="support_messages"); op.drop_index("ix_support_messages_author_id", table_name="support_messages"); op.drop_table("support_messages"); op.drop_index("ix_support_tickets_status_priority", table_name="support_tickets"); op.drop_index("ix_support_tickets_customer_updated", table_name="support_tickets"); op.drop_index("ix_support_tickets_assigned_to", table_name="support_tickets"); op.drop_index("ix_support_tickets_order_id", table_name="support_tickets"); op.drop_index("ix_support_tickets_customer_id", table_name="support_tickets"); op.drop_table("support_tickets")
