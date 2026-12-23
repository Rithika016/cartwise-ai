from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.document import SupportDocument
from app.models.user import User
from app.schemas.rag import DocumentOut, RagAskRequest, RagAskResponse
from app.services.rag_service import ask_rag

router = APIRouter(prefix="/rag", tags=["rag"])


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    category: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    stmt = select(SupportDocument).order_by(SupportDocument.doc_code)
    if category:
        stmt = stmt.where(SupportDocument.category == category.strip().lower())
    docs = list(db.scalars(stmt).all())
    return [DocumentOut.model_validate(d) for d in docs]


@router.post("/ask", response_model=RagAskResponse)
def rag_ask(
    req: RagAskRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> RagAskResponse:
    return ask_rag(db, question=req.question, category=req.category, top_k=req.top_k)
