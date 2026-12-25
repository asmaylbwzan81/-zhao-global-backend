"""Step 7: supplier_pid on supplier_products + sync_revisions table

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Needed to re-query a specific supplier product later (price sync).
    # Nullable: existing rows imported before this column existed won't have
    # it until they're re-imported — the sync simply skips those, it never
    # guesses.
    op.add_column(
        "supplier_products",
        sa.Column("supplier_pid", sa.String(120), nullable=True),
    )

    op.create_table(
        "sync_revisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("sync_log_id", sa.Integer, sa.ForeignKey("sync_log.id"), nullable=True),
        sa.Column("old_base_cost_usd", sa.Float, nullable=False),
        sa.Column("new_base_cost_usd", sa.Float, nullable=False),
        sa.Column("old_retail_price_usd", sa.Float, nullable=False),
        sa.Column("new_retail_price_usd", sa.Float, nullable=False),
        sa.Column("change_percent", sa.Float, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(120), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("sync_revisions")
    op.drop_column("supplier_products", "supplier_pid")
