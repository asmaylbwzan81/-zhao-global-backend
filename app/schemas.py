from pydantic import BaseModel, ConfigDict


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class MeResponse(BaseModel):
    username: str
    role: str


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    display_name: str
    active: bool


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str
    status: str
    retail_price_usd: float
    stock_status: str


class ImportJobRequest(BaseModel):
    keyword: str
    max_items: int = 20


class ImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int
    query_or_category: str
    status: str
    items_found: int
    items_new: int
    items_updated: int
    error: str | None = None


class SupplierProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_sku: str
    raw_name: str
    raw_price: float
    raw_currency: str
    raw_category: str | None = None


class StorefrontProductOut(BaseModel):
    """Public shape returned to the customer-facing app. Deliberately
    narrower than ProductOut — no supplier_product_id, no cost/margin
    fields, nothing internal, ever."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    category: str
    images: list[str]
    retail_price_usd: float
    stock_status: str


class ReviewDecisionRequest(BaseModel):
    shipping_cost_usd: float = 0.0
    margin_percent: float | None = None  # None -> server's default margin


class ReviewDecisionOut(BaseModel):
    """What ZHAO Admin shows right after an approve/reject click — enough
    to update the row in place without re-fetching the whole list."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: str
    retail_price_usd: float
    base_cost_usd: float
    shipping_cost_usd: float
    margin_percent: float


class SyncRevisionOut(BaseModel):
    """Step 7: one pending price change found during a scheduled sync,
    waiting for an admin to approve or reject it. Includes the product's
    own name so ZHAO Admin can show a readable list without a second
    lookup."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    old_retail_price_usd: float
    new_retail_price_usd: float
    change_percent: float
    status: str


class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str


class SyncLogOut(BaseModel):
    """What a manual "run sync now" call returns — a summary of what the
    run found, not the revisions themselves (those are listed separately
    so a slow or failed run doesn't block seeing older pending ones)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    products_checked: int
    price_changes_detected: int
    stock_changes_detected: int
