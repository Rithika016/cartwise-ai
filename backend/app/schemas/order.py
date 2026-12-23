from datetime import datetime

from pydantic import BaseModel, Field


class OrderItemOut(BaseModel):
    id: int
    product_id: int
    asin: str
    product_title: str
    quantity: int
    unit_price_inr: float
    is_returnable: bool


class ShipmentEventOut(BaseModel):
    id: int
    status: str
    location: str
    description: str
    event_time: datetime

    model_config = {"from_attributes": True}


class OrderOut(BaseModel):
    id: int
    order_number: str
    status: str
    total_inr: float
    currency: str
    return_window_days: int
    delivered_at: datetime | None
    created_at: datetime
    items: list[OrderItemOut]
    shipment_events: list[ShipmentEventOut]


class ReturnEligibilityOut(BaseModel):
    order_number: str
    eligible: bool
    reason: str
    days_since_delivery: int | None = None
    return_window_days: int
    estimated_refund_inr: float = 0.0


class ReturnCreateRequest(BaseModel):
    order_number: str = Field(min_length=4, max_length=64)
    reason: str = Field(min_length=5, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=128)


class ReturnOut(BaseModel):
    id: int
    return_number: str
    order_number: str
    reason: str
    status: str
    refund_amount_inr: float
    policy_notes: str
    created_at: datetime
