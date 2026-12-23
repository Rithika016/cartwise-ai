from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class InventoryOut(BaseModel):
    stock_qty: int
    reserved_qty: int
    available_qty: int
    warehouse_code: str
    is_active: bool


class ProductOut(BaseModel):
    id: int
    asin: str
    title: str
    brand: str | None
    category: str
    description: str
    historical_price_inr: float | None
    live_price_inr: float | None
    price_source: str
    rating: float | None
    rating_count: int | None
    ram_gb: int | None
    storage_gb: int | None
    battery_hours: float | None
    processor: str | None
    screen_size_inches: float | None
    weight_kg: float | None
    specs_json: dict[str, Any]
    source_dataset: str
    dataset_version: str
    inventory: InventoryOut | None = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProductListOut(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int


class CompareRequest(BaseModel):
    asins: list[str] = Field(min_length=2, max_length=5)
    max_price_inr: float | None = Field(default=None, gt=0)
    min_ram_gb: int | None = Field(default=None, ge=1)
    min_battery_hours: float | None = Field(default=None, gt=0)
    preferred_brand: str | None = None


class ProductComparisonItem(BaseModel):
    asin: str
    title: str
    brand: str | None
    live_price_inr: float | None
    historical_price_inr: float | None
    ram_gb: int | None
    storage_gb: int | None
    battery_hours: float | None
    processor: str | None
    rating: float | None
    in_stock: bool
    constraints_met: bool
    constraint_violations: list[str]
    fit_score: float


class CompareResponse(BaseModel):
    items: list[ProductComparisonItem]
    recommended_asin: str | None
    summary: str
