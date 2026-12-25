"""
ZHAO Admin — Step 2 scope only: login, "who am I", and empty Suppliers /
Products lists. No import, no approve/reject yet (Steps 3 and 5).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin
from app.db import get_db
from app.models import AdminUser, Supplier, Product
from app.schemas import LoginRequest, LoginResponse, MeResponse, SupplierOut, ProductOut
from app.security import verify_password, create_access_token

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(AdminUser).where(AdminUser.username == body.username))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(body.password, user.password_hash):
        # Same error for "no such user" and "wrong password" — never reveal
        # which one it was.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    token = create_access_token(subject=user.username, role=user.role)
    return LoginResponse(access_token=token, username=user.username, role=user.role)


@router.get("/me", response_model=MeResponse)
async def me(current=Depends(get_current_admin)):
    return MeResponse(username=current["sub"], role=current["role"])


@router.get("/suppliers", response_model=list[SupplierOut])
async def list_suppliers(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(Supplier))
    return result.scalars().all()


@router.get("/products", response_model=list[ProductOut])
async def list_products(
    db: AsyncSession = Depends(get_db),
    current=Depends(get_current_admin),
):
    result = await db.execute(select(Product))
    return result.scalars().all()
