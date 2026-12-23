"""Initial CartWise AI schema with pgvector and FTS support.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa

from app.db.base import Base
import app.models  # noqa: F401

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_products_search_tsv "
            "ON products USING gin (to_tsvector('english', coalesce(search_text, '')))"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_content_tsv "
            "ON document_chunks USING gin (to_tsvector('english', coalesce(content, '')))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
