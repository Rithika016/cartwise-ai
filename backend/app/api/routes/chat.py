from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.agent.graph import run_agent_turn
from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import AgentTaskRun, Conversation, Message
from app.models.user import User
from app.schemas.agent import (
    AgentTaskRunOut,
    ChatRequest,
    ChatResponse,
    ConversationDetailOut,
    ConversationSummaryOut,
    MessageOut,
    ToolTraceOut,
)
from app.schemas.rag import CitationOut

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    return run_agent_turn(
        db=db,
        user=current_user,
        message=req.message,
        conversation_id=req.conversation_id,
    )


@router.get("/conversations", response_model=list[ConversationSummaryOut])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummaryOut]:
    stmt = select(Conversation).order_by(Conversation.updated_at.desc())
    if current_user.role != "admin":
        stmt = stmt.where(Conversation.user_id == current_user.id)
    convs = list(db.scalars(stmt.limit(50)).all())

    results: list[ConversationSummaryOut] = []
    for c in convs:
        msg_count = int(
            db.scalar(select(func.count(Message.id)).where(Message.conversation_id == c.id)) or 0
        )
        results.append(
            ConversationSummaryOut(
                id=c.id,
                title=c.title,
                created_at=c.created_at,
                updated_at=c.updated_at,
                message_count=msg_count,
            )
        )
    return results


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    conv = db.scalar(
        select(Conversation)
        .options(joinedload(Conversation.messages))
        .where(Conversation.id == conversation_id)
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if conv.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return ConversationDetailOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                citations=[CitationOut.model_validate(c) for c in (m.citations_json or [])],
                tool_calls=[ToolTraceOut.model_validate(t) for t in (m.tool_calls_json or [])],
                metadata=m.metadata_json or {},
                created_at=m.created_at,
            )
            for m in conv.messages
        ],
    )


@router.get("/tasks", response_model=list[AgentTaskRunOut])
def list_task_runs(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AgentTaskRunOut]:
    stmt = select(AgentTaskRun).order_by(AgentTaskRun.created_at.desc()).limit(limit)
    if current_user.role != "admin":
        stmt = stmt.where(AgentTaskRun.user_id == current_user.id)
    rows = list(db.scalars(stmt).all())
    return [AgentTaskRunOut.model_validate(r) for r in rows]
