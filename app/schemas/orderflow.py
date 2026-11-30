from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field

UserRole = Literal["customer", "merchant", "admin"]
OrderStatus = Literal["pending", "paid", "failed", "cancelled", "refunded"]
PaymentStatus = Literal["initiated", "authorized", "succeeded", "failed", "refunded"]
WebhookEventType = Literal[
    "payment.authorized",
    "payment.succeeded",
    "payment.failed",
    "payment.refunded",
    "order.cancelled",
]


# --- Auth & Users ---
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "customer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    role: str
    api_key: str
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Products ---
class ProductCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    price_cents: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    stock_quantity: int = Field(ge=0)


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    description: str | None
    price_cents: int
    currency: str
    stock_quantity: int
    version: int
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Orders ---
class OrderItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1000)


class OrderItemOut(BaseModel):
    id: int
    product_id: int
    quantity: int
    unit_price_cents: int
    model_config = ConfigDict(from_attributes=True)


class OrderCreate(BaseModel):
    items: list[OrderItemCreate] = Field(min_length=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class OrderStatusUpdate(BaseModel):
    status: Literal["cancelled", "failed"]


class OrderOut(BaseModel):
    id: int
    user_id: int
    status: str
    total_amount_cents: int
    currency: str
    idempotency_key: str | None
    items: list[OrderItemOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Payments & Refunds ---
class PaymentCreate(BaseModel):
    order_id: int = Field(gt=0)
    simulate_outcome: Literal["succeeded", "failed", "authorized"] = "succeeded"


class RefundRequest(BaseModel):
    reason: str | None = Field(default="Customer requested simulated refund", max_length=240)


class PaymentOut(BaseModel):
    id: int
    order_id: int
    provider_ref: str
    amount_cents: int
    currency: str
    status: str
    idempotency_key: str
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Idempotency & Webhooks ---
class IdempotencyRecordOut(BaseModel):
    id: int
    idempotency_key: str
    endpoint: str
    request_hash: str
    response_status: int | None
    locked_at: datetime | None
    expires_at: datetime
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class WebhookPayload(BaseModel):
    event_id: str = Field(min_length=3, max_length=128)
    event_type: WebhookEventType
    payment_id: int | None = None
    order_id: int | None = None
    provider_ref: str | None = None
    occurred_at: datetime
    data: dict[str, Any] = Field(default_factory=dict)


class WebhookEventOut(BaseModel):
    id: int
    event_id: str
    event_type: str
    payload_json: dict[str, Any]
    signature_valid: bool
    processing_status: str
    attempts: int
    error_message: str | None
    occurred_at: datetime
    processed_at: datetime | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class WebhookTestPayloadRequest(BaseModel):
    event_id: str = Field(min_length=3, max_length=128)
    event_type: WebhookEventType
    payment_id: int | None = None
    order_id: int | None = None
    provider_ref: str | None = None
    occurred_at: datetime | None = None
    tamper_signature: bool = False


class WebhookTestPayloadResponse(BaseModel):
    payload: dict[str, Any]
    raw_body: str
    signature: str
