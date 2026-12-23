from datetime import datetime

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    id: int
    doc_code: str
    title: str
    category: str
    source_path: str
    doc_version: str
    total_pages: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CitationOut(BaseModel):
    doc_code: str
    title: str
    doc_version: str
    page_number: int
    section_title: str
    chunk_index: int
    score: float
    excerpt: str


class RagAskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    category: str | None = None
    top_k: int = Field(default=4, ge=1, le=10)


class RagAskResponse(BaseModel):
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None = None
    confidence: float
    provider_mode: str
    latency_ms: float
    citations: list[CitationOut]
