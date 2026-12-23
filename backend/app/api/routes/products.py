from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.db.session import get_db
from app.models.product import Product
from app.schemas.product import CompareRequest, CompareResponse, ProductListOut, ProductOut
from app.schemas.search import SearchRequest, SearchResponse
from app.services.product_service import compare_products
from app.services.search_service import product_to_out, search_products

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=ProductListOut)
def list_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=50),
    category: str | None = None,
    brand: str | None = None,
    db: Session = Depends(get_db),
) -> ProductListOut:
    stmt = select(Product).options(joinedload(Product.inventory))
    count_stmt = select(func.count(Product.id))
    if category:
        stmt = stmt.where(func.lower(Product.category) == category.strip().lower())
        count_stmt = count_stmt.where(func.lower(Product.category) == category.strip().lower())
    if brand:
        stmt = stmt.where(func.lower(Product.brand) == brand.strip().lower())
        count_stmt = count_stmt.where(func.lower(Product.brand) == brand.strip().lower())

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(Product.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return ProductListOut(
        items=[product_to_out(p) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/categories", response_model=list[str])
def list_categories(db: Session = Depends(get_db)) -> list[str]:
    rows = db.scalars(select(Product.category).distinct().order_by(Product.category)).all()
    return [str(r) for r in rows]


@router.get("/{asin}", response_model=ProductOut)
def get_product(asin: str, db: Session = Depends(get_db)) -> ProductOut:
    prod = db.scalar(
        select(Product)
        .options(joinedload(Product.inventory))
        .where(Product.asin == asin.strip().upper())
    )
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product_to_out(prod)


@router.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, db: Session = Depends(get_db)) -> SearchResponse:
    return search_products(db, req)


@router.post("/compare", response_model=CompareResponse)
def compare(req: CompareRequest, db: Session = Depends(get_db)) -> CompareResponse:
    return compare_products(db, req)
