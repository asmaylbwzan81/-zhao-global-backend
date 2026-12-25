"""
Step 1 smoke test, part 1: does the schema itself even execute?

This runs with a throwaway in-memory SQLite engine — no network, no Railway
credentials needed. It's not a stand-in for testing against real Postgres,
it just catches "the schema file has a typo / a bad FK / a bad default"
before we ever point it at the real database.

Run: python -m pytest tests/test_schema.py -v
"""
from sqlalchemy import create_engine
from app.models import Base


def test_schema_creates_cleanly():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    table_names = set(Base.metadata.tables.keys())
    expected = {
        "suppliers", "fx_rates", "supplier_products", "import_jobs",
        "products", "product_variants", "price_history", "admin_users",
        "sync_log",
    }
    assert expected.issubset(table_names), f"missing tables: {expected - table_names}"


def test_supplier_product_dedupe_constraint_exists():
    """The dedupe guarantee for Step 3 (never import the same supplier item
    twice) lives in the database, not in application code that could be
    forgotten. Confirm the unique constraint is actually declared."""
    table = Base.metadata.tables["supplier_products"]
    unique_cols = set()
    for constraint in table.constraints:
        if constraint.__class__.__name__ == "UniqueConstraint":
            unique_cols = {c.name for c in constraint.columns}
    assert unique_cols == {"supplier_id", "supplier_sku"}
