from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.order import Order, OrderItem, ReturnRequest
from app.models.user import AuditLog, User
from app.schemas.order import (
    OrderOut,
    ReturnCreateRequest,
    ReturnEligibilityOut,
    ReturnOut,
)
from app.services.order_service import (
    create_return_request,
    evaluate_return_eligibility,
    get_authorized_order,
    order_to_out,
)

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=list[OrderOut])
def list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    stmt = (
        select(Order)
        .options(
            joinedload(Order.items).joinedload(OrderItem.product),
            joinedload(Order.shipment_events),
        )
        .order_by(Order.created_at.desc())
    )
    if current_user.role != "admin":
        stmt = stmt.where(Order.user_id == current_user.id)

    orders = list(
        db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).unique().all()
    )
    return [order_to_out(o) for o in orders]


@router.get("/returns/me", response_model=list[ReturnOut])
def list_my_returns(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReturnOut]:
    stmt = select(ReturnRequest).order_by(ReturnRequest.created_at.desc())
    if current_user.role != "admin":
        stmt = stmt.where(ReturnRequest.user_id == current_user.id)
    rows = list(db.scalars(stmt).all())
    out: list[ReturnOut] = []
    for r in rows:
        order = db.get(Order, r.order_id)
        out.append(
            ReturnOut(
                id=r.id,
                return_number=r.return_number,
                order_number=order.order_number if order else "",
                reason=r.reason,
                status=r.status,
                refund_amount_inr=r.refund_amount_inr,
                policy_notes=r.policy_notes,
                created_at=r.created_at,
            )
        )
    return out


@router.get("/{order_number}", response_model=OrderOut)
def get_order(
    order_number: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = get_authorized_order(db, order_number, current_user)
    return order_to_out(order)


@router.get("/{order_number}/return-eligibility", response_model=ReturnEligibilityOut)
def check_return_eligibility(
    order_number: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReturnEligibilityOut:
    order = get_authorized_order(db, order_number, current_user)
    return evaluate_return_eligibility(order)


@router.post("/returns", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
def submit_return(
    req: ReturnCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReturnOut:
    res = create_return_request(db, req, current_user)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="RETURN_REQUEST_CREATED",
            resource_type="return_request",
            resource_id=res.return_number,
            details={"order_number": res.order_number, "refund_inr": res.refund_amount_inr},
            ip_address=request.client.host if request.client else None,
        )
    )
    db.commit()
    return res
