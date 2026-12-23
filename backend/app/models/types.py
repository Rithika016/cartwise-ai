from typing import Any

from sqlalchemy import JSON
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings

PgVector: type[Any] | None
try:
    from pgvector.sqlalchemy import Vector as _PgVector

    PgVector = _PgVector
except ImportError:  # pragma: no cover - optional in lightweight test envs
    PgVector = None


class EmbeddingType(TypeDecorator[list[float]]):
    """Uses pgvector Vector(dim) on PostgreSQL when available, JSON elsewhere."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = 768) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Any) -> Any:
        settings = get_settings()
        if dialect.name == "postgresql" and PgVector is not None and settings.is_postgres:
            return dialect.type_descriptor(PgVector(self.dim))
        return dialect.type_descriptor(JSON())
