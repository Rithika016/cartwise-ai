import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.etl.product_etl import (
    generate_reproducible_raw_catalog,
    load_raw_records_from_file,
    run_product_etl,
)
from app.etl.synthetic_seed import (
    seed_evaluation_cases,
    seed_orders_and_returns,
    seed_support_documents,
    seed_users,
)
from app.models.product import Product

logger = logging.getLogger(__name__)


def bootstrap_database(
    db: Session,
    product_count: int = 5000,
    raw_file: Path | None = None,
    generate_embeddings: bool = True,
) -> dict[str, int]:
    """Idempotently seed products, users, orders, support docs, and evaluation cases."""
    customer, _ = seed_users(db)

    existing_products = db.query(Product).count()
    inserted_products = 0
    if existing_products == 0:
        if raw_file and raw_file.exists():
            raw_rows = load_raw_records_from_file(raw_file)
            source = raw_file.name
        else:
            raw_rows = generate_reproducible_raw_catalog(count=product_count, seed=42)
            source = "amazon_products_2023_subset"
        stats = run_product_etl(
            db,
            raw_rows=raw_rows,
            source_dataset=source,
            generate_embeddings=generate_embeddings,
        )
        inserted_products = stats.inserted

    orders_created = seed_orders_and_returns(db, customer=customer, seed=42)
    docs_created = seed_support_documents(db)
    evals_created = seed_evaluation_cases(db)
    return {
        "products_inserted": inserted_products,
        "orders_created": orders_created,
        "documents_created": docs_created,
        "evaluation_cases_created": evals_created,
    }


def main() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        summary = bootstrap_database(db, product_count=5000, generate_embeddings=True)
        print("CartWise AI bootstrap summary:", summary)


if __name__ == "__main__":
    main()
