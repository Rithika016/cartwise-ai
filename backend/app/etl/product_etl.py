import csv
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product import Inventory, Product
from app.services.gemini_client import GeminiClient

_RAM_RE = re.compile(r"\b(\d{1,3})\s*GB\s*(?:RAM|DDR\d|LPDDR\d|Memory)\b", re.IGNORECASE)
_STORAGE_RE = re.compile(r"\b(\d{3,4}\s*GB|\d\s*TB)\s*(?:SSD|NVMe|HDD|Storage)\b", re.IGNORECASE)
_BATTERY_RE = re.compile(r"\b(\d{1,2}(?:\.\d)?)\s*(?:hours?|hrs?)\s*(?:battery|backup)?\b", re.IGNORECASE)
_SCREEN_RE = re.compile(r"\b(\d{2}(?:\.\d)?)\s*(?:-?inch|\"|in)\b", re.IGNORECASE)


class RawProductRecord(BaseModel):
    asin: str = Field(min_length=4, max_length=32)
    title: str = Field(min_length=2, max_length=512)
    brand: str | None = None
    category: str = Field(default="Electronics", max_length=128)
    description: str = ""
    price: float | str | None = None
    currency: str = "INR"
    rating: float | None = Field(default=None, ge=0.0, le=5.0)
    rating_count: int | None = Field(default=None, ge=0)
    ram_gb: int | None = None
    storage_gb: int | None = None
    battery_hours: float | None = None
    processor: str | None = None
    screen_size_inches: float | None = None
    weight_kg: float | None = None
    specs: dict[str, Any] = Field(default_factory=dict)

    @field_validator("asin")
    @classmethod
    def normalize_asin(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned:
            raise ValueError("ASIN cannot be empty")
        return cleaned

    @field_validator("title")
    @classmethod
    def normalize_title(cls, v: str) -> str:
        return " ".join(v.strip().split())


@dataclass
class EtlStats:
    raw_rows: int
    valid_rows: int
    duplicates_skipped: int
    invalid_rows: int
    inserted: int
    updated: int


def parse_price_to_inr(price: float | str | None, currency: str = "INR") -> float | None:
    if price is None:
        return None
    if isinstance(price, (int, float)):
        val = float(price)
    else:
        cleaned = re.sub(r"[^\d.]", "", str(price))
        if not cleaned:
            return None
        try:
            val = float(cleaned)
        except ValueError:
            return None
    if val <= 0:
        return None
    if currency.upper() == "USD":
        return round(val * 84.0, 2)
    return round(val, 2)


def extract_verified_specs(record: RawProductRecord) -> dict[str, Any]:
    """Extract only explicitly stated specs from title/description; never invent missing values."""
    text = f"{record.title} {record.description}"

    ram_gb = record.ram_gb
    if ram_gb is None:
        m = _RAM_RE.search(text)
        if m:
            ram_gb = int(m.group(1))

    storage_gb = record.storage_gb
    if storage_gb is None:
        m = _STORAGE_RE.search(text)
        if m:
            raw = m.group(1).upper().replace(" ", "")
            storage_gb = int(raw[:-2]) * 1024 if raw.endswith("TB") else int(raw[:-2])

    battery_hours = record.battery_hours
    if battery_hours is None:
        m = _BATTERY_RE.search(text)
        if m:
            battery_hours = float(m.group(1))

    screen_size = record.screen_size_inches
    if screen_size is None:
        m = _SCREEN_RE.search(text)
        if m:
            screen_size = float(m.group(1))

    return {
        "ram_gb": ram_gb,
        "storage_gb": storage_gb,
        "battery_hours": battery_hours,
        "screen_size_inches": screen_size,
    }


def load_raw_records_from_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        rows: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("products", [])
    if suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"Unsupported ETL file format: {suffix}")


def generate_reproducible_raw_catalog(count: int = 5000, seed: int = 42) -> list[dict[str, Any]]:
    """Generate a reproducible 5,000-product Amazon Products 2023-style subset.

    Includes intentional duplicates (to exercise deduplication) and realistic missing specs
    so downstream search/comparison never assumes all fields are populated.
    """
    rng = random.Random(seed)
    brands_by_cat = {
        "Laptops": ["Lenovo", "HP", "Dell", "ASUS", "Acer", "Apple", "MSI"],
        "Smartphones": ["Samsung", "OnePlus", "Xiaomi", "Apple", "Realme", "Nothing"],
        "Headphones": ["Sony", "Sennheiser", "boAt", "JBL", "Bose", "Audio-Technica"],
        "Monitors": ["LG", "Dell", "BenQ", "Samsung", "Acer"],
        "Tablets": ["Apple", "Samsung", "Lenovo", "Xiaomi"],
        "Accessories": ["Logitech", "Anker", "Belkin", "UGREEN", "SanDisk"],
    }
    processors = [
        "Intel Core i5-13420H",
        "Intel Core i7-1360P",
        "AMD Ryzen 5 7530U",
        "AMD Ryzen 7 7735HS",
        "Apple M2",
        "Apple M3",
        "Intel Core Ultra 5 125H",
    ]
    categories = list(brands_by_cat.keys())
    records: list[dict[str, Any]] = []

    # Curated flagship laptops at the start for predictable E2E & ESCI benchmarks
    curated = [
        {
            "asin": "B0CWLAP001",
            "title": "Lenovo IdeaPad Slim 5 14-inch Laptop 16GB RAM 512GB SSD",
            "brand": "Lenovo",
            "category": "Laptops",
            "description": "14-inch FHD IPS display, 16GB LPDDR5 RAM, 512GB NVMe SSD, up to 11.5 hours battery life, rapid charge.",
            "price": 62990.0,
            "rating": 4.5,
            "rating_count": 1420,
            "ram_gb": 16,
            "storage_gb": 512,
            "battery_hours": 11.5,
            "processor": "AMD Ryzen 7 7735HS",
            "screen_size_inches": 14.0,
            "weight_kg": 1.46,
        },
        {
            "asin": "B0CWLAP002",
            "title": "ASUS Vivobook 16X 16GB RAM 512GB SSD Creator Laptop",
            "brand": "ASUS",
            "category": "Laptops",
            "description": "16-inch anti-glare display, 16GB RAM, 512GB SSD, 9.0 hours battery backup, backlit keyboard.",
            "price": 66490.0,
            "rating": 4.4,
            "rating_count": 980,
            "ram_gb": 16,
            "storage_gb": 512,
            "battery_hours": 9.0,
            "processor": "Intel Core i5-13420H",
            "screen_size_inches": 16.0,
            "weight_kg": 1.80,
        },
        {
            "asin": "B0CWLAP003",
            "title": "HP Pavilion Aero 13 16GB RAM 1TB SSD Ultralight Laptop",
            "brand": "HP",
            "category": "Laptops",
            "description": "Ultralight 0.99 kg magnesium chassis, 16GB RAM, 1TB SSD, 12.5 hours battery life.",
            "price": 69490.0,
            "rating": 4.6,
            "rating_count": 2150,
            "ram_gb": 16,
            "storage_gb": 1024,
            "battery_hours": 12.5,
            "processor": "AMD Ryzen 7 7735HS",
            "screen_size_inches": 13.3,
            "weight_kg": 0.99,
        },
        {
            "asin": "B0CWLAP004",
            "title": "Dell Inspiron 15 8GB RAM 512GB SSD Student Laptop",
            "brand": "Dell",
            "category": "Laptops",
            "description": "15.6-inch FHD display, 8GB RAM, 512GB SSD, 7.5 hours battery life.",
            "price": 46990.0,
            "rating": 4.2,
            "rating_count": 1840,
            "ram_gb": 8,
            "storage_gb": 512,
            "battery_hours": 7.5,
            "processor": "Intel Core i5-13420H",
            "screen_size_inches": 15.6,
            "weight_kg": 1.65,
        },
        {
            "asin": "B0CWLAP005",
            "title": "Apple MacBook Air M2 16GB RAM 512GB SSD",
            "brand": "Apple",
            "category": "Laptops",
            "description": "13.6-inch Liquid Retina display, Apple M2 chip, 16GB unified memory, 18.0 hours battery life.",
            "price": 94990.0,
            "rating": 4.8,
            "rating_count": 5320,
            "ram_gb": 16,
            "storage_gb": 512,
            "battery_hours": 18.0,
            "processor": "Apple M2",
            "screen_size_inches": 13.6,
            "weight_kg": 1.24,
        },
        {
            "asin": "B0CWHDP001",
            "title": "Sony WH-1000XM5 Wireless Noise Cancelling Headphones",
            "brand": "Sony",
            "category": "Headphones",
            "description": "Industry-leading ANC, 30.0 hours battery life, multipoint Bluetooth, USB-C fast charging.",
            "price": 26990.0,
            "rating": 4.7,
            "rating_count": 4120,
            "battery_hours": 30.0,
            "weight_kg": 0.25,
        },
    ]
    records.extend(curated)

    for idx in range(len(curated), count):
        cat = categories[idx % len(categories)]
        brand = rng.choice(brands_by_cat[cat])
        asin = f"B0CW{idx:06d}"

        if cat == "Laptops":
            ram = rng.choice([8, 16, 16, 32])
            storage = rng.choice([256, 512, 512, 1024])
            battery = round(rng.uniform(5.5, 16.0), 1) if rng.random() > 0.12 else None
            proc = rng.choice(processors)
            screen = rng.choice([13.3, 14.0, 15.6, 16.0])
            weight = round(rng.uniform(1.05, 2.35), 2) if rng.random() > 0.15 else None
            base_price = 36000 + (ram * 1200) + (storage * 18) + rng.randint(-4000, 14000)
            title = f"{brand} Book {idx} {screen}-inch {ram}GB RAM {storage}GB SSD Laptop"
            desc = (
                f"{brand} {cat[:-1]} powered by {proc}, {ram}GB RAM, {storage}GB SSD"
                + (f", up to {battery} hours battery life." if battery else ".")
            )
        elif cat == "Smartphones":
            ram = rng.choice([6, 8, 12, 16])
            storage = rng.choice([128, 256, 512])
            battery = round(rng.uniform(12.0, 24.0), 1) if rng.random() > 0.1 else None
            proc = None
            screen = rng.choice([6.1, 6.4, 6.7])
            weight = round(rng.uniform(0.17, 0.22), 2)
            base_price = 14999 + (ram * 1800) + (storage * 35) + rng.randint(-2000, 12000)
            title = f"{brand} Phone {idx} 5G {ram}GB RAM {storage}GB"
            desc = f"{screen}-inch AMOLED display, {ram}GB RAM, {storage}GB storage, 5G smartphone."
        elif cat == "Headphones":
            ram = None
            storage = None
            battery = round(rng.uniform(15.0, 45.0), 1) if rng.random() > 0.1 else None
            proc = None
            screen = None
            weight = round(rng.uniform(0.18, 0.34), 2)
            base_price = rng.randint(1999, 29990)
            title = f"{brand} Studio ANC Wireless Headphones Series {idx}"
            desc = "Active noise cancellation, Bluetooth 5.3" + (
                f", {battery} hours battery." if battery else "."
            )
        elif cat == "Monitors":
            ram = None
            storage = None
            battery = None
            proc = None
            screen = rng.choice([24.0, 27.0, 32.0])
            weight = round(rng.uniform(3.8, 7.2), 2)
            base_price = rng.randint(9999, 42990)
            title = f"{brand} {screen}-inch QHD IPS Monitor M{idx}"
            desc = f"{screen}-inch IPS panel, USB-C hub, ergonomic stand."
        elif cat == "Tablets":
            ram = rng.choice([4, 8, 12])
            storage = rng.choice([64, 128, 256, 512])
            battery = round(rng.uniform(9.0, 14.0), 1)
            proc = None
            screen = rng.choice([10.9, 11.0, 12.9])
            weight = round(rng.uniform(0.45, 0.65), 2)
            base_price = rng.randint(17990, 74990)
            title = f"{brand} Pad {idx} {screen}-inch {ram}GB RAM {storage}GB"
            desc = f"{screen}-inch tablet with {ram}GB RAM and {battery} hours battery."
        else:
            ram = None
            storage = None
            battery = None
            proc = None
            screen = None
            weight = round(rng.uniform(0.05, 0.45), 2)
            base_price = rng.randint(799, 6999)
            title = f"{brand} USB-C GaN Hub & Dock Pro {idx}"
            desc = f"Compatible with laptops and tablets, durable aluminum shell."

        records.append(
            {
                "asin": asin,
                "title": title,
                "brand": brand,
                "category": cat,
                "description": desc,
                "price": float(max(499, base_price)),
                "rating": round(rng.uniform(3.4, 4.9), 1),
                "rating_count": rng.randint(15, 4500),
                "ram_gb": ram,
                "storage_gb": storage,
                "battery_hours": battery,
                "processor": proc,
                "screen_size_inches": screen,
                "weight_kg": weight,
            }
        )

    # Inject 5 intentional duplicates to test ETL deduplication
    records.extend(records[:5])
    return records


def run_product_etl(
    db: Session,
    raw_rows: list[dict[str, Any]],
    source_dataset: str = "amazon_products_2023_subset",
    dataset_version: str = "2023.1.0",
    embed_client: GeminiClient | None = None,
    generate_embeddings: bool = True,
    stock_probability: float = 0.85,
    seed: int = 42,
) -> EtlStats:
    """Validate, deduplicate, normalize, and upsert products + optional store inventory."""
    rng = random.Random(seed)
    seen_asins: set[str] = set()
    valid_records: list[RawProductRecord] = []
    duplicates_skipped = 0
    invalid_rows = 0

    for row in raw_rows:
        try:
            rec = RawProductRecord.model_validate(row)
        except Exception:
            invalid_rows += 1
            continue
        if rec.asin in seen_asins:
            duplicates_skipped += 1
            continue
        seen_asins.add(rec.asin)
        valid_records.append(rec)

    existing_map = {
        p.asin: p for p in db.scalars(select(Product).where(Product.asin.in_(seen_asins))).all()
    }

    client = embed_client or GeminiClient()
    inserted = 0
    updated = 0

    for idx, rec in enumerate(valid_records):
        hist_price = parse_price_to_inr(rec.price, rec.currency)
        specs = extract_verified_specs(rec)
        search_text = " ".join(
            str(x)
            for x in [
                rec.title,
                rec.brand or "",
                rec.category,
                rec.description,
                rec.processor or "",
                f"{specs['ram_gb']}GB RAM" if specs["ram_gb"] else "",
                f"{specs['storage_gb']}GB SSD" if specs["storage_gb"] else "",
            ]
            if x
        )
        embedding = client.embed_text(search_text) if generate_embeddings else None

        # Only stocked store items get an authoritative live_price_inr and Inventory row
        is_stocked = rec.asin.startswith("B0CWLAP") or rec.asin.startswith("B0CWHDP") or (rng.random() < stock_probability)
        live_price = hist_price if (is_stocked and hist_price is not None) else None

        product = existing_map.get(rec.asin)
        if product is None:
            product = Product(
                asin=rec.asin,
                title=rec.title,
                brand=rec.brand,
                category=rec.category,
                description=rec.description,
                historical_price_inr=hist_price,
                live_price_inr=live_price,
                rating=rec.rating,
                rating_count=rec.rating_count,
                ram_gb=specs["ram_gb"],
                storage_gb=specs["storage_gb"],
                battery_hours=specs["battery_hours"],
                processor=rec.processor,
                screen_size_inches=specs["screen_size_inches"],
                weight_kg=rec.weight_kg,
                specs_json=rec.specs,
                source_dataset=source_dataset,
                dataset_version=dataset_version,
                search_text=search_text,
                embedding=embedding,
            )
            db.add(product)
            db.flush()
            if is_stocked:
                qty = 25 if rec.asin.startswith("B0CWLAP") else rng.randint(0, 40)
                db.add(
                    Inventory(
                        product_id=product.id,
                        stock_qty=qty,
                        reserved_qty=0,
                        warehouse_code=rng.choice(["BLR-1", "BOM-2", "DEL-1"]),
                        is_active=True,
                    )
                )
            inserted += 1
        else:
            product.title = rec.title
            product.brand = rec.brand
            product.category = rec.category
            product.description = rec.description
            product.historical_price_inr = hist_price
            product.ram_gb = specs["ram_gb"]
            product.storage_gb = specs["storage_gb"]
            product.battery_hours = specs["battery_hours"]
            product.processor = rec.processor
            product.screen_size_inches = specs["screen_size_inches"]
            product.weight_kg = rec.weight_kg
            product.search_text = search_text
            if embedding is not None:
                product.embedding = embedding
            updated += 1

        if idx % 500 == 0 and idx > 0:
            db.flush()

    db.commit()
    return EtlStats(
        raw_rows=len(raw_rows),
        valid_rows=len(valid_records),
        duplicates_skipped=duplicates_skipped,
        invalid_rows=invalid_rows,
        inserted=inserted,
        updated=updated,
    )
