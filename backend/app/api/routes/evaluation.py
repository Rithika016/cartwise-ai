from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import AgentTaskRun
from app.models.document import SupportDocument
from app.models.evaluation import EvaluationCase, EvaluationResult, EvaluationRun
from app.models.order import Order
from app.models.product import Product
from app.models.user import User
from app.schemas.evaluation import (
    EvaluationResultOut,
    EvaluationRunDetailOut,
    EvaluationRunOut,
    EvaluationRunRequest,
)
from app.services.eval_service import run_evaluation_suite

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


def _run_to_out(run: EvaluationRun) -> EvaluationRunOut:
    pass_rate = round(run.passed_cases / max(1, run.total_cases), 4)
    return EvaluationRunOut(
        id=run.id,
        run_name=run.run_name,
        dataset_version=run.dataset_version,
        provider_mode=run.provider_mode,
        total_cases=run.total_cases,
        passed_cases=run.passed_cases,
        pass_rate=pass_rate,
        metrics_json=run.metrics_json or {},
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


@router.get("/summary")
def system_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return {
        "catalog_products": int(db.scalar(select(func.count(Product.id))) or 0),
        "support_documents": int(db.scalar(select(func.count(SupportDocument.id))) or 0),
        "evaluation_cases": int(db.scalar(select(func.count(EvaluationCase.id))) or 0),
        "orders_count": int(db.scalar(select(func.count(Order.id))) or 0),
        "agent_task_runs": int(db.scalar(select(func.count(AgentTaskRun.id))) or 0),
        "latest_eval_runs": [
            _run_to_out(r).model_dump()
            for r in db.scalars(select(EvaluationRun).order_by(EvaluationRun.id.desc()).limit(5)).all()
        ],
    }


@router.post("/runs", response_model=EvaluationRunOut, status_code=status.HTTP_201_CREATED)
def trigger_evaluation(
    req: EvaluationRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationRunOut:
    run = run_evaluation_suite(db=db, user=current_user, req=req)
    return _run_to_out(run)


@router.get("/runs", response_model=list[EvaluationRunOut])
def list_evaluation_runs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EvaluationRunOut]:
    runs = list(db.scalars(select(EvaluationRun).order_by(EvaluationRun.id.desc()).limit(20)).all())
    return [_run_to_out(r) for r in runs]


@router.get("/runs/{run_id}", response_model=EvaluationRunDetailOut)
def get_evaluation_run(
    run_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationRunDetailOut:
    run = db.scalar(
        select(EvaluationRun)
        .options(joinedload(EvaluationRun.results).joinedload(EvaluationResult.case))
        .where(EvaluationRun.id == run_id)
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found")
    base = _run_to_out(run)
    return EvaluationRunDetailOut(
        **base.model_dump(),
        results=[
            EvaluationResultOut(
                case_code=res.case.case_code if res.case else str(res.case_id),
                category=res.case.category if res.case else "unknown",
                passed=res.passed,
                score=res.score,
                latency_ms=res.latency_ms,
                details=res.details_json or {},
            )
            for res in run.results
        ],
    )
