"""
Step 6: the first and only endpoint the customer-facing app (MatjarApp)
is allowed to read from. No auth — this is meant to be public, like any
storefront API — but it is STRUCTURALLY limited to status == 'approved'.
A product sitting at pending_review or rejected can never be returned
here, no matter what; that's enforced in the query itself, not by
remembering to filter it out somewhere else.

This is purely additive: nothing here touches ZHAO Admin's own
endpoints, and the existing app's IndexedDB-based catalog keeps working
exactly as before whether or not it ever calls this endpoint.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Product
from app.schemas import StorefrontProductOut

router = APIRouter(prefix="/api/storefront", tags=["storefront"])


@router.get("/products", response_model=list[StorefrontProductOut])
async def list_storefront_products(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Product).where(Product.status == "approved")
    )
    return result.scalars().all()
