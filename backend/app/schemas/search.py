from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.product import ProductOut


class SearchFilters(BaseModel):
    category: str | None = None
    brand: str | None = None
    max_price_inr: float | None = Field(default=None, gt=0)
    min_price_inr: float | None = Field(default=None, ge=0)
    min_ram_gb: int | None = Field(default=None, ge=1)
    min_storage_gb: int | None = Field(default=None, ge=1)
    min_battery_hours: float | None = Field(default=None, gt=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    in_stock_only: bool = False


class SearchRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    mode: Literal["lexical", "semantic", "hybrid"] = "hybrid"
    lexical_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    semantic_weight: float = Field(default=0.55, ge=0.0, le=1.0)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=12, ge=1, le=50)


class SearchHit(BaseModel):
    product: ProductOut
    score: float
    lexical_score: float
    semantic_score: float
    matched_constraints: list[str]


class SearchResponse(BaseModel):
    query: str
    mode: str
    total_candidates_after_filters: int
    page: int
    page_size: int
    latency_ms: float
    hits: list[SearchHit]
