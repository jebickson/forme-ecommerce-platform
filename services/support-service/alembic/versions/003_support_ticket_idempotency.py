from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "003_support_ticket_idempotency"
down_revision = "002_support_status_history"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("support_tickets", sa.Column("client_request_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index(
        "uq_support_ticket_customer_request",
        "support_tickets",
        ["customer_id", "client_request_id"],
        unique=True,
        postgresql_where=sa.text("client_request_id IS NOT NULL"),
    )

def downgrade():
    op.drop_index("uq_support_ticket_customer_request", table_name="support_tickets")
    op.drop_column("support_tickets", "client_request_id")
