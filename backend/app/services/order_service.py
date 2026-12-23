from datetime import datetime, timezone
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.order import Order, OrderItem, ReturnRequest
from app.models.user import User
from app.schemas.order import (
    OrderItemOut,
    OrderOut,
    ReturnCreateRequest,
    ReturnEligibilityOut,
    ReturnOut,
    ShipmentEventOut,
)


def order_to_out(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        order_number=order.order_number,
        status=order.status,
        total_inr=order.total_inr,
        currency=order.currency,
        return_window_days=order.return_window_days,
        delivered_at=order.delivered_at,
        created_at=order.created_at,
        items=[
            OrderItemOut(
                id=item.id,
                product_id=item.product_id,
                asin=item.product.asin if item.product else "",
                product_title=item.product.title if item.product else "Unknown Product",
                quantity=item.quantity,
                unit_price_inr=item.unit_price_inr,
                is_returnable=item.is_returnable,
            )
            for item in order.items
        ],
        shipment_events=[ShipmentEventOut.model_validate(ev) for ev in order.shipment_events],
    )


def get_authorized_order(db: Session, order_number: str, user: User) -> Order:
    """Fetch order and enforce ownership (or admin role)."""
    order = db.scalar(
        select(Order)
        .options(
            joinedload(Order.items).joinedload(OrderItem.product),
            joinedload(Order.shipment_events),
            joinedload(Order.returns),
        )
        .where(Order.order_number == order_number.strip().upper())
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.user_id != user.id and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this order",
        )
    return order


def evaluate_return_eligibility(order: Order) -> ReturnEligibilityOut:
    """Deterministic business-rule check for return eligibility."""
    if order.status != "DELIVERED" or order.delivered_at is None:
        return ReturnEligibilityOut(
            order_number=order.order_number,
            eligible=False,
            reason=f"Order status is {order.status}; only DELIVERED orders can be returned.",
            days_since_delivery=None,
            return_window_days=order.return_window_days,
            estimated_refund_inr=0.0,
        )

    existing_active = [r for r in order.returns if r.status in ("APPROVED", "PENDING")]
    if existing_active:
        return ReturnEligibilityOut(
            order_number=order.order_number,
            eligible=False,
            reason=f"A return request ({existing_active[0].return_number}) already exists for this order.",
            days_since_delivery=None,
            return_window_days=order.return_window_days,
            estimated_refund_inr=0.0,
        )

    delivered_at = order.delivered_at
    if delivered_at.tzinfo is None:
        delivered_at = delivered_at.replace(tzinfo=timezone.utc)
    days_since = max(0, (datetime.now(timezone.utc) - delivered_at).days)

    if days_since > order.return_window_days:
        return ReturnEligibilityOut(
            order_number=order.order_number,
            eligible=False,
            reason=(
                f"Return window expired ({days_since} days since delivery exceeds "
                f"{order.return_window_days}-day policy)."
            ),
            days_since_delivery=days_since,
            return_window_days=order.return_window_days,
            estimated_refund_inr=0.0,
        )

    returnable_total = sum(
        item.unit_price_inr * item.quantity for item in order.items if item.is_returnable
    )
    if returnable_total <= 0:
        return ReturnEligibilityOut(
            order_number=order.order_number,
            eligible=False,
            reason="No returnable items in this order.",
            days_since_delivery=days_since,
            return_window_days=order.return_window_days,
            estimated_refund_inr=0.0,
        )

    return ReturnEligibilityOut(
        order_number=order.order_number,
        eligible=True,
        reason=(
            f"Eligible for return ({days_since} of {order.return_window_days} days elapsed)."
        ),
        days_since_delivery=days_since,
        return_window_days=order.return_window_days,
        estimated_refund_inr=round(returnable_total, 2),
    )


def create_return_request(
    db: Session,
    req: ReturnCreateRequest,
    user: User,
) -> ReturnOut:
    """Idempotently create a return request after deterministic eligibility validation."""
    if req.idempotency_key:
        existing_idem = db.scalar(
            select(ReturnRequest).where(ReturnRequest.idempotency_key == req.idempotency_key)
        )
        if existing_idem is not None:
            if existing_idem.user_id != user.id and user.role != "admin":
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
            order = db.scalar(select(Order).where(Order.id == existing_idem.order_id))
            return ReturnOut(
                id=existing_idem.id,
                return_number=existing_idem.return_number,
                order_number=order.order_number if order else req.order_number,
                reason=existing_idem.reason,
                status=existing_idem.status,
                refund_amount_inr=existing_idem.refund_amount_inr,
                policy_notes=existing_idem.policy_notes,
                created_at=existing_idem.created_at,
            )

    order = get_authorized_order(db, req.order_number, user)
    elig = evaluate_return_eligibility(order)
    if not elig.eligible:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=elig.reason)

    ret = ReturnRequest(
        return_number=f"CW-RET-{uuid.uuid4().hex[:8].upper()}",
        order_id=order.id,
        user_id=user.id,
        reason=req.reason.strip(),
        status="APPROVED",
        refund_amount_inr=elig.estimated_refund_inr,
        policy_notes=elig.reason,
        idempotency_key=req.idempotency_key,
    )
    db.add(ret)
    db.commit()
    db.refresh(ret)
    return ReturnOut(
        id=ret.id,
        return_number=ret.return_number,
        order_number=order.order_number,
        reason=ret.reason,
        status=ret.status,
        refund_amount_inr=ret.refund_amount_inr,
        policy_notes=ret.policy_notes,
        created_at=ret.created_at,
    )
