import math
import re
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.telemetry import SEARCH_LATENCY
from app.models.product import Inventory, Product
from app.schemas.product import InventoryOut, ProductOut
from app.schemas.search import SearchFilters, SearchHit, SearchRequest, SearchResponse
from app.services.gemini_client import GeminiClient

_WORD_RE = re.compile(r"[a-z0-9]+")


def _cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, (dot / (na * nb) + 1.0) / 2.0))


def _lexical_overlap_score(query_tokens: list[str], product: Product) -> float:
    if not query_tokens:
        return 0.5
    haystack = f"{product.title} {product.brand or ''} {product.category} {product.search_text}".lower()
    hay_tokens = set(_WORD_RE.findall(haystack))
    if not hay_tokens:
        return 0.0
    hits = sum(1 for tok in query_tokens if tok in hay_tokens)
    title_lower = product.title.lower()
    title_bonus = 0.25 if any(tok in title_lower for tok in query_tokens) else 0.0
    return min(1.0, (hits / len(query_tokens)) * 0.75 + title_bonus)


def product_to_out(product: Product) -> ProductOut:
    inv_out: InventoryOut | None = None
    if product.inventory is not None:
        avail = max(0, product.inventory.stock_qty - product.inventory.reserved_qty)
        inv_out = InventoryOut(
            stock_qty=product.inventory.stock_qty,
            reserved_qty=product.inventory.reserved_qty,
            available_qty=avail,
            warehouse_code=product.inventory.warehouse_code,
            is_active=product.inventory.is_active,
        )
    price_source = "live_store" if product.live_price_inr is not None else "historical_dataset"
    return ProductOut(
        id=product.id,
        asin=product.asin,
        title=product.title,
        brand=product.brand,
        category=product.category,
        description=product.description,
        historical_price_inr=product.historical_price_inr,
        live_price_inr=product.live_price_inr,
        price_source=price_source,
        rating=product.rating,
        rating_count=product.rating_count,
        ram_gb=product.ram_gb,
        storage_gb=product.storage_gb,
        battery_hours=product.battery_hours,
        processor=product.processor,
        screen_size_inches=product.screen_size_inches,
        weight_kg=product.weight_kg,
        specs_json=product.specs_json or {},
        source_dataset=product.source_dataset,
        dataset_version=product.dataset_version,
        inventory=inv_out,
        updated_at=product.updated_at,
    )


def _apply_hard_filters(stmt: Any, filters: SearchFilters) -> tuple[Any, list[str]]:
    """Apply authoritative hard SQL constraints BEFORE any semantic/lexical ranking."""
    matched: list[str] = []
    effective_price = func.coalesce(Product.live_price_inr, Product.historical_price_inr)

    if filters.category:
        stmt = stmt.where(func.lower(Product.category) == filters.category.strip().lower())
        matched.append(f"category={filters.category}")
    if filters.brand:
        stmt = stmt.where(func.lower(Product.brand) == filters.brand.strip().lower())
        matched.append(f"brand={filters.brand}")
    if filters.max_price_inr is not None:
        stmt = stmt.where(effective_price.is_not(None), effective_price <= filters.max_price_inr)
        matched.append(f"max_price_inr<={filters.max_price_inr}")
    if filters.min_price_inr is not None:
        stmt = stmt.where(effective_price.is_not(None), effective_price >= filters.min_price_inr)
        matched.append(f"min_price_inr>={filters.min_price_inr}")
    if filters.min_ram_gb is not None:
        stmt = stmt.where(Product.ram_gb.is_not(None), Product.ram_gb >= filters.min_ram_gb)
        matched.append(f"ram_gb>={filters.min_ram_gb}")
    if filters.min_storage_gb is not None:
        stmt = stmt.where(Product.storage_gb.is_not(None), Product.storage_gb >= filters.min_storage_gb)
        matched.append(f"storage_gb>={filters.min_storage_gb}")
    if filters.min_battery_hours is not None:
        stmt = stmt.where(Product.battery_hours.is_not(None), Product.battery_hours >= filters.min_battery_hours)
        matched.append(f"battery_hours>={filters.min_battery_hours}")
    if filters.min_rating is not None:
        stmt = stmt.where(Product.rating.is_not(None), Product.rating >= filters.min_rating)
        matched.append(f"rating>={filters.min_rating}")
    if filters.in_stock_only:
        stmt = stmt.join(Inventory, Inventory.product_id == Product.id).where(
            Inventory.is_active.is_(True),
            (Inventory.stock_qty - Inventory.reserved_qty) > 0,
        )
        matched.append("in_stock_only=true")

    return stmt, matched


def search_products(
    db: Session,
    req: SearchRequest,
    embed_client: GeminiClient | None = None,
) -> SearchResponse:
    """Execute constraint-first lexical, semantic, or hybrid product search."""
    t0 = time.perf_counter()
    stmt = select(Product).options(joinedload(Product.inventory))
    stmt, matched_constraints = _apply_hard_filters(stmt, req.filters)

    candidates = list(db.scalars(stmt).unique().all())
    total_candidates = len(candidates)

    query_tokens = _WORD_RE.findall(req.query.lower())
    query_vec: list[float] | None = None
    if req.mode in ("semantic", "hybrid") and req.query.strip():
        client = embed_client or GeminiClient()
        query_vec = client.embed_text(req.query)

    total_w = req.lexical_weight + req.semantic_weight
    lex_w = req.lexical_weight / total_w if total_w > 0 else 0.5
    sem_w = req.semantic_weight / total_w if total_w > 0 else 0.5

    scored_hits: list[tuple[float, float, float, Product]] = []
    for prod in candidates:
        lex_score = _lexical_overlap_score(query_tokens, prod)
        sem_score = _cosine_similarity(query_vec, prod.embedding) if query_vec else 0.5

        if req.mode == "lexical":
            score = lex_score
        elif req.mode == "semantic":
            score = sem_score
        else:
            score = lex_w * lex_score + sem_w * sem_score

        # Small tie-breaker for verified rating & in-stock availability
        rating_boost = ((prod.rating or 0.0) / 5.0) * 0.05
        scored_hits.append((round(score + rating_boost, 4), round(lex_score, 4), round(sem_score, 4), prod))

    scored_hits.sort(key=lambda item: item[0], reverse=True)

    start = (req.page - 1) * req.page_size
    end = start + req.page_size
    page_items = scored_hits[start:end]

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    SEARCH_LATENCY.labels(mode=req.mode).observe(elapsed_ms / 1000.0)

    return SearchResponse(
        query=req.query,
        mode=req.mode,
        total_candidates_after_filters=total_candidates,
        page=req.page,
        page_size=req.page_size,
        latency_ms=elapsed_ms,
        hits=[
            SearchHit(
                product=product_to_out(prod),
                score=score,
                lexical_score=lex_s,
                semantic_score=sem_s,
                matched_constraints=matched_constraints,
            )
            for score, lex_s, sem_s, prod in page_items
        ],
    )
