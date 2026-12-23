from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.product import Product
from app.schemas.product import CompareRequest, CompareResponse, ProductComparisonItem


def compare_products(db: Session, req: CompareRequest) -> CompareResponse:
    """Compare products deterministically against explicit customer constraints."""
    normalized_asins = [a.strip().upper() for a in req.asins]
    products = list(
        db.scalars(
            select(Product)
            .options(joinedload(Product.inventory))
            .where(Product.asin.in_(normalized_asins))
        )
        .unique()
        .all()
    )
    by_asin = {p.asin: p for p in products}

    items: list[ProductComparisonItem] = []
    for asin in normalized_asins:
        prod = by_asin.get(asin)
        if prod is None:
            continue

        violations: list[str] = []
        effective_price = prod.live_price_inr if prod.live_price_inr is not None else prod.historical_price_inr
        in_stock = bool(
            prod.inventory
            and prod.inventory.is_active
            and (prod.inventory.stock_qty - prod.inventory.reserved_qty) > 0
        )

        if req.max_price_inr is not None:
            if effective_price is None:
                violations.append("Price unavailable")
            elif effective_price > req.max_price_inr:
                violations.append(f"Price ₹{effective_price:,.0f} exceeds ₹{req.max_price_inr:,.0f}")

        if req.min_ram_gb is not None:
            if prod.ram_gb is None:
                violations.append("RAM specification missing")
            elif prod.ram_gb < req.min_ram_gb:
                violations.append(f"RAM {prod.ram_gb}GB below {req.min_ram_gb}GB")

        if req.min_battery_hours is not None:
            if prod.battery_hours is None:
                violations.append("Battery life specification missing")
            elif prod.battery_hours < req.min_battery_hours:
                violations.append(f"Battery {prod.battery_hours}h below {req.min_battery_hours}h")

        if req.preferred_brand and (prod.brand or "").lower() != req.preferred_brand.strip().lower():
            violations.append(f"Brand {prod.brand or 'Unknown'} != {req.preferred_brand}")

        constraints_met = len(violations) == 0
        fit_score = 0.0
        if constraints_met:
            fit_score += 0.50
        if in_stock:
            fit_score += 0.15
        fit_score += ((prod.rating or 0.0) / 5.0) * 0.20
        if prod.battery_hours:
            fit_score += min(1.0, prod.battery_hours / 16.0) * 0.15

        items.append(
            ProductComparisonItem(
                asin=prod.asin,
                title=prod.title,
                brand=prod.brand,
                live_price_inr=prod.live_price_inr,
                historical_price_inr=prod.historical_price_inr,
                ram_gb=prod.ram_gb,
                storage_gb=prod.storage_gb,
                battery_hours=prod.battery_hours,
                processor=prod.processor,
                rating=prod.rating,
                in_stock=in_stock,
                constraints_met=constraints_met,
                constraint_violations=violations,
                fit_score=round(fit_score, 4),
            )
        )

    items.sort(key=lambda x: (x.constraints_met, x.in_stock, x.fit_score), reverse=True)
    recommended = next((i.asin for i in items if i.constraints_met), None)
    if recommended:
        top = next(i for i in items if i.asin == recommended)
        summary = (
            f"Recommended {top.title} ({top.asin}): satisfies all constraints with fit score "
            f"{top.fit_score:.2f}."
        )
    elif items:
        summary = "No compared product satisfies every requested constraint; review violations below."
    else:
        summary = "No matching products found for the supplied ASINs."

    return CompareResponse(items=items, recommended_asin=recommended, summary=summary)
