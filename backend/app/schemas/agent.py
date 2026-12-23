from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.rag import CitationOut


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None


class ToolTraceOut(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    status: str
    summary: str


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    citations: list[CitationOut] = Field(default_factory=list)
    tool_calls: list[ToolTraceOut] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationSummaryOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int


class ConversationDetailOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut]


class ChatResponse(BaseModel):
    conversation_id: int
    intent: str
    answer: str
    citations: list[CitationOut]
    tool_calls: list[ToolTraceOut]
    extracted_constraints: dict[str, Any]
    provider_mode: str
    latency_ms: float
    task_run_id: int


class AgentTaskRunOut(BaseModel):
    id: int
    conversation_id: int | None
    intent: str
    status: str
    constraints_json: dict[str, Any]
    tools_used_json: list[Any]
    latency_ms: float
    token_usage_json: dict[str, Any]
    estimated_cost_usd: float
    error_message: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
