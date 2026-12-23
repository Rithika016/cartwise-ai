from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.product import Product
from app.models.user import User
from app.schemas.product import CompareRequest
from app.schemas.search import SearchFilters, SearchRequest
from app.services.order_service import evaluate_return_eligibility, get_authorized_order
from app.services.product_service import compare_products
from app.services.rag_service import ask_rag
from app.services.search_service import search_products


class ProductSearchToolArgs(BaseModel):
    query: str = ""
    category: str | None = None
    brand: str | None = None
    max_price_inr: float | None = Field(default=None, gt=0)
    min_ram_gb: int | None = Field(default=None, ge=1)
    min_battery_hours: float | None = Field(default=None, gt=0)
    in_stock_only: bool = False
    limit: int = Field(default=5, ge=1, le=20)


class CompareToolArgs(BaseModel):
    asins: list[str] = Field(min_length=2, max_length=5)
    max_price_inr: float | None = None
    min_ram_gb: int | None = None
    min_battery_hours: float | None = None


class InventoryToolArgs(BaseModel):
    asin: str = Field(min_length=4, max_length=32)


class OrderToolArgs(BaseModel):
    order_number: str = Field(min_length=4, max_length=64)


class RagToolArgs(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    category: str | None = None


def tool_search_products(db: Session, args: ProductSearchToolArgs) -> dict[str, Any]:
    resp = search_products(
        db,
        SearchRequest(
            query=args.query,
            mode="hybrid",
            filters=SearchFilters(
                category=args.category,
                brand=args.brand,
                max_price_inr=args.max_price_inr,
                min_ram_gb=args.min_ram_gb,
                min_battery_hours=args.min_battery_hours,
                in_stock_only=args.in_stock_only,
            ),
            page=1,
            page_size=args.limit,
        ),
    )
    return {
        "total_candidates": resp.total_candidates_after_filters,
        "products": [
            {
                "asin": h.product.asin,
                "title": h.product.title,
                "brand": h.product.brand,
                "live_price_inr": h.product.live_price_inr,
                "historical_price_inr": h.product.historical_price_inr,
                "price_source": h.product.price_source,
                "ram_gb": h.product.ram_gb,
                "storage_gb": h.product.storage_gb,
                "battery_hours": h.product.battery_hours,
                "rating": h.product.rating,
                "available_qty": h.product.inventory.available_qty if h.product.inventory else 0,
                "score": h.score,
            }
            for h in resp.hits
        ],
    }


def tool_compare_products(db: Session, args: CompareToolArgs) -> dict[str, Any]:
    res = compare_products(
        db,
        CompareRequest(
            asins=args.asins,
            max_price_inr=args.max_price_inr,
            min_ram_gb=args.min_ram_gb,
            min_battery_hours=args.min_battery_hours,
        ),
    )
    return res.model_dump()


def tool_check_inventory(db: Session, args: InventoryToolArgs) -> dict[str, Any]:
    prod = db.scalar(
        select(Product)
        .options(joinedload(Product.inventory))
        .where(Product.asin == args.asin.strip().upper())
    )
    if prod is None:
        return {"found": False, "asin": args.asin.upper(), "in_stock": False, "available_qty": 0}

    avail = 0
    warehouse = None
    if prod.inventory and prod.inventory.is_active:
        avail = max(0, prod.inventory.stock_qty - prod.inventory.reserved_qty)
        warehouse = prod.inventory.warehouse_code

    return {
        "found": True,
        "asin": prod.asin,
        "title": prod.title,
        "live_price_inr": prod.live_price_inr,
        "historical_price_inr": prod.historical_price_inr,
        "price_source": "live_store" if prod.live_price_inr is not None else "historical_dataset",
        "in_stock": avail > 0,
        "available_qty": avail,
        "warehouse_code": warehouse,
    }


def tool_get_order_status(db: Session, user: User, args: OrderToolArgs) -> dict[str, Any]:
    try:
        order = get_authorized_order(db, args.order_number, user)
    except HTTPException as exc:
        return {"found": False, "error": exc.detail}
    return {
        "found": True,
        "order_number": order.order_number,
        "status": order.status,
        "total_inr": order.total_inr,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "latest_event": (
            {
                "status": order.shipment_events[-1].status,
                "location": order.shipment_events[-1].location,
                "description": order.shipment_events[-1].description,
            }
            if order.shipment_events
            else None
        ),
    }


def tool_check_return_eligibility(db: Session, user: User, args: OrderToolArgs) -> dict[str, Any]:
    try:
        order = get_authorized_order(db, args.order_number, user)
    except HTTPException as exc:
        return {"found": False, "eligible": False, "reason": exc.detail}
    elig = evaluate_return_eligibility(order)
    return {"found": True, **elig.model_dump()}


def tool_ask_support_rag(db: Session, args: RagToolArgs) -> dict[str, Any]:
    res = ask_rag(db, question=args.question, category=args.category)
    return res.model_dump()
