from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.orderflow import Order, Payment, WebhookEvent
from app.schemas.orderflow import WebhookPayload
from app.services.state_machine import (
    InvalidStateTransitionError,
    validate_order_transition,
    validate_payment_transition,
)


def ingest_webhook_event(
    db: Session,
    *,
    payload: WebhookPayload,
    signature_valid: bool,
    raw_error: str | None = None,
) -> WebhookEvent:
    """
    Ingests a simulated provider webhook with idempotency by `event_id`
    and safe out-of-order transition handling.
    """
    now = datetime.now(timezone.utc)
    existing = db.scalar(
        select(WebhookEvent).where(WebhookEvent.event_id == payload.event_id).with_for_update()
    )
    if existing:
        existing.attempts += 1
        if not existing.signature_valid and signature_valid:
            existing.signature_valid = True
            existing.error_message = None
            event = existing
        else:
            existing.processing_status = "ignored_duplicate"
            existing.processed_at = now
            db.commit()
            db.refresh(existing)
            return existing
    else:
        event = WebhookEvent(
            event_id=payload.event_id,
            event_type=payload.event_type,
            payload_json=payload.model_dump(mode="json"),
            signature_valid=signature_valid,
            processing_status="received",
            attempts=1,
            error_message=raw_error,
            occurred_at=payload.occurred_at,
        )
        db.add(event)
        db.flush()

    if not signature_valid:
        event.processing_status = "failed"
        event.error_message = raw_error or "Invalid HMAC signature."
        event.processed_at = now
        db.commit()
        db.refresh(event)
        return event

    # Locate target payment / order
    payment: Payment | None = None
    if payload.payment_id is not None:
        payment = db.scalar(select(Payment).where(Payment.id == payload.payment_id).with_for_update())
    elif payload.provider_ref:
        payment = db.scalar(select(Payment).where(Payment.provider_ref == payload.provider_ref).with_for_update())

    order: Order | None = None
    if payload.order_id is not None:
        order = db.scalar(select(Order).where(Order.id == payload.order_id).with_for_update())
    elif payment is not None:
        order = db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update())

    if payload.event_type.startswith("payment.") and payment is None:
        event.processing_status = "ignored_out_of_order"
        event.error_message = "Target payment not found yet (out-of-order or unknown payment)."
        event.processed_at = now
        db.commit()
        db.refresh(event)
        return event

    if payload.event_type == "order.cancelled" and order is None:
        event.processing_status = "ignored_out_of_order"
        event.error_message = "Target order not found yet."
        event.processed_at = now
        db.commit()
        db.refresh(event)
        return event

    try:
        if payload.event_type == "payment.authorized" and payment:
            validate_payment_transition(payment.status, "authorized")
            payment.status = "authorized"
        elif payload.event_type == "payment.succeeded" and payment:
            validate_payment_transition(payment.status, "succeeded")
            payment.status = "succeeded"
            if order:
                validate_order_transition(order.status, "paid")
                order.status = "paid"
        elif payload.event_type == "payment.failed" and payment:
            validate_payment_transition(payment.status, "failed")
            payment.status = "failed"
            if order:
                validate_order_transition(order.status, "failed")
                order.status = "failed"
        elif payload.event_type == "payment.refunded" and payment:
            validate_payment_transition(payment.status, "refunded")
            payment.status = "refunded"
            if order:
                validate_order_transition(order.status, "refunded")
                order.status = "refunded"
        elif payload.event_type == "order.cancelled" and order:
            validate_order_transition(order.status, "cancelled")
            order.status = "cancelled"

        event.processing_status = "processed"
        event.processed_at = now
    except InvalidStateTransitionError as exc:
        event.processing_status = "ignored_out_of_order"
        event.error_message = str(exc)
        event.processed_at = now

    db.commit()
    db.refresh(event)
    return event