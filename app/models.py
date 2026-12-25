"""
ZHAO Global Phase 2 schema.

Display currency is USD only (confirmed 2026-12-25). Every cost that
originates from a supplier is kept in its native currency AND converted
to USD at import/sync time, so nothing has to be re-derived later if the
display currency ever changes again.
"""
from datetime import datetime
from sqlalchemy import (
    String, Float, Integer, Boolean, ForeignKey, DateTime, Text, JSON,
    UniqueConstraint, func
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)          # e.g. 'cjdropshipping'
    display_name: Mapped[str] = mapped_column(String(120))
    api_base_url: Mapped[str] = mapped_column(String(255))
    credentials_ref: Mapped[str] = mapped_column(String(120))           # name of the Railway env var, never the key itself
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FxRate(Base):
    __tablename__ = "fx_rates"

    id: Mapped[int] = mapped_column(primary_key=True)
    base_currency: Mapped[str] = mapped_column(String(3))               # e.g. 'CNY'
    quote_currency: Mapped[str] = mapped_column(String(3))              # always 'USD' for now
    rate: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupplierProduct(Base):
    """Raw staging mirror of whatever the supplier API returns. Nothing here
    is customer-visible — it only becomes a real product after a human
    approves it in ZHAO Admin (see Product.status)."""
    __tablename__ = "supplier_products"
    __table_args__ = (UniqueConstraint("supplier_id", "supplier_sku", name="uq_supplier_sku"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    supplier_sku: Mapped[str] = mapped_column(String(120))
    # The supplier's own product id (CJ's `pid`) — distinct from supplier_sku
    # and needed to re-query this exact product later (Step 7 price sync).
    # Nullable: rows imported before Step 7 won't have it until re-imported.
    supplier_pid: Mapped[str] = mapped_column(String(120), nullable=True)
    raw_name: Mapped[str] = mapped_column(String(500))
    raw_description: Mapped[str] = mapped_column(Text, nullable=True)
    raw_price: Mapped[float] = mapped_column(Float)
    raw_currency: Mapped[str] = mapped_column(String(3))                # native supplier currency, e.g. 'CNY'
    raw_images: Mapped[list] = mapped_column(JSON, default=list)
    raw_variants: Mapped[list] = mapped_column(JSON, default=list)      # [{attributes:{color,size}, stock_qty, price_delta}]
    raw_category: Mapped[str] = mapped_column(String(120), nullable=True)
    last_fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    supplier: Mapped["Supplier"] = relationship()


class ImportJob(Base):
    __tablename__ = "import_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    query_or_category: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|running|done|failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    items_found: Mapped[int] = mapped_column(Integer, default=0)
    items_new: Mapped[int] = mapped_column(Integer, default=0)
    items_updated: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, nullable=True)


class Product(Base):
    """The real, curated catalog. status='approved' is the ONLY thing the
    customer-facing app is ever allowed to read (see Step 6)."""
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_product_id: Mapped[int] = mapped_column(ForeignKey("supplier_products.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(120))
    images: Mapped[list] = mapped_column(JSON, default=list)

    base_cost_native: Mapped[float] = mapped_column(Float)               # cost as quoted by the supplier
    base_cost_currency: Mapped[str] = mapped_column(String(3))           # e.g. 'CNY'
    base_cost_usd: Mapped[float] = mapped_column(Float)                  # converted at approval/sync time
    shipping_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    margin_percent: Mapped[float] = mapped_column(Float)
    retail_price_usd: Mapped[float] = mapped_column(Float)               # (cost+shipping) * (1+margin%)

    status: Mapped[str] = mapped_column(String(20), default="pending_review")  # pending_review|approved|rejected|archived
    stock_status: Mapped[str] = mapped_column(String(20), default="unknown")   # in_stock|out_of_stock|unknown

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str] = mapped_column(String(120), nullable=True)


class ProductVariant(Base):
    __tablename__ = "product_variants"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    supplier_variant_id: Mapped[str] = mapped_column(String(120), nullable=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)         # {"color":"yellow","size":"24/25"}
    stock_qty: Mapped[int] = mapped_column(Integer, default=0)
    price_delta_usd: Mapped[float] = mapped_column(Float, default=0)


class PriceHistory(Base):
    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    old_price_usd: Mapped[float] = mapped_column(Float)
    new_price_usd: Mapped[float] = mapped_column(Float)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str] = mapped_column(String(255))                     # 'initial_import' | 'supplier_price_change' | 'manual_admin_edit'


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SyncLog(Base):
    __tablename__ = "sync_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    products_checked: Mapped[int] = mapped_column(Integer, default=0)
    price_changes_detected: Mapped[int] = mapped_column(Integer, default=0)
    stock_changes_detected: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)


class SyncRevision(Base):
    """Step 7: a price change detected for an already-approved product during
    a scheduled supplier sync. NEVER applied automatically — this row just
    sits as 'pending' until an admin (either account, same rule as Step 5)
    approves or rejects it in ZHAO Admin. Only approval touches the real
    Product row."""
    __tablename__ = "sync_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    sync_log_id: Mapped[int] = mapped_column(ForeignKey("sync_log.id"), nullable=True)

    old_base_cost_usd: Mapped[float] = mapped_column(Float)
    new_base_cost_usd: Mapped[float] = mapped_column(Float)
    old_retail_price_usd: Mapped[float] = mapped_column(Float)
    new_retail_price_usd: Mapped[float] = mapped_column(Float)
    change_percent: Mapped[float] = mapped_column(Float)  # |new-old| / old * 100, for sorting/flagging

    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|approved|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str] = mapped_column(String(120), nullable=True)

    product: Mapped["Product"] = relationship()
