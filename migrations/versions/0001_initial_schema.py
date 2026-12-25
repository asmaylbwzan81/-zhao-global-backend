"""initial ZHAO Global schema

Revision ID: 0001
Revises:
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(40), unique=True, nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("api_base_url", sa.String(255), nullable=False),
        sa.Column("credentials_ref", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "fx_rates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("base_currency", sa.String(3), nullable=False),
        sa.Column("quote_currency", sa.String(3), nullable=False),
        sa.Column("rate", sa.Float, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "supplier_products",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("supplier_sku", sa.String(120), nullable=False),
        sa.Column("raw_name", sa.String(500), nullable=False),
        sa.Column("raw_description", sa.Text, nullable=True),
        sa.Column("raw_price", sa.Float, nullable=False),
        sa.Column("raw_currency", sa.String(3), nullable=False),
        sa.Column("raw_images", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("raw_variants", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("raw_category", sa.String(120), nullable=True),
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("supplier_id", "supplier_sku", name="uq_supplier_sku"),
    )

    op.create_table(
        "import_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("query_or_category", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("items_found", sa.Integer, nullable=False, server_default="0"),
        sa.Column("items_new", sa.Integer, nullable=False, server_default="0"),
        sa.Column("items_updated", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text, nullable=True),
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supplier_product_id", sa.Integer, sa.ForeignKey("supplier_products.id"), nullable=True),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("category", sa.String(120), nullable=False),
        sa.Column("images", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("base_cost_native", sa.Float, nullable=False),
        sa.Column("base_cost_currency", sa.String(3), nullable=False),
        sa.Column("base_cost_usd", sa.Float, nullable=False),
        sa.Column("shipping_cost_usd", sa.Float, nullable=False, server_default="0"),
        sa.Column("margin_percent", sa.Float, nullable=False),
        sa.Column("retail_price_usd", sa.Float, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("stock_status", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(120), nullable=True),
    )

    op.create_table(
        "product_variants",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("supplier_variant_id", sa.String(120), nullable=True),
        sa.Column("attributes", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("stock_qty", sa.Integer, nullable=False, server_default="0"),
        sa.Column("price_delta_usd", sa.Float, nullable=False, server_default="0"),
    )

    op.create_table(
        "price_history",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False),
        sa.Column("old_price_usd", sa.Float, nullable=False),
        sa.Column("new_price_usd", sa.Float, nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("reason", sa.String(255), nullable=False),
    )

    op.create_table(
        "admin_users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String(80), unique=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="admin"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "sync_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("products_checked", sa.Integer, nullable=False, server_default="0"),
        sa.Column("price_changes_detected", sa.Integer, nullable=False, server_default="0"),
        sa.Column("stock_changes_detected", sa.Integer, nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("sync_log")
    op.drop_table("admin_users")
    op.drop_table("price_history")
    op.drop_table("product_variants")
    op.drop_table("products")
    op.drop_table("import_jobs")
    op.drop_table("supplier_products")
    op.drop_table("fx_rates")
    op.drop_table("suppliers")
