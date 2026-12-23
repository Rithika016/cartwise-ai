from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EvaluationRunRequest(BaseModel):
    run_name: str = Field(default="baseline-eval", min_length=2, max_length=120)
    dataset_version: str = Field(default="1.0.0", max_length=32)
    categories: list[str] | None = None


class EvaluationResultOut(BaseModel):
    case_code: str
    category: str
    passed: bool
    score: float
    latency_ms: float
    details: dict[str, Any]


class EvaluationRunOut(BaseModel):
    id: int
    run_name: str
    dataset_version: str
    provider_mode: str
    total_cases: int
    passed_cases: int
    pass_rate: float
    metrics_json: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None


class EvaluationRunDetailOut(EvaluationRunOut):
    results: list[EvaluationResultOut]
