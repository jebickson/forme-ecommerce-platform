"""Store product interactions and recommendation preferences."""

from alembic import op
import sqlalchemy as sa

revision = "b4c5d6e7f809"
down_revision = "6f7a8b9c0d1e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_interactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("event_type IN ('view', 'impression', 'click')", name="ck_product_interactions_event_type"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_interactions_user_id", "product_interactions", ["user_id"])
    op.create_index("ix_product_interactions_user_created", "product_interactions", ["user_id", "created_at"])
    op.create_index("ix_product_interactions_product_event_created", "product_interactions", ["product_id", "event_type", "created_at"])
    op.create_table(
        "recommendation_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("personalized_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "recommendation_config",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("limits", sa.JSON(), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("recommendation_config")
    op.drop_table("recommendation_preferences")
    op.drop_index("ix_product_interactions_product_event_created", table_name="product_interactions")
    op.drop_index("ix_product_interactions_user_created", table_name="product_interactions")
    op.drop_index("ix_product_interactions_user_id", table_name="product_interactions")
    op.drop_table("product_interactions")
