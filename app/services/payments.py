import uuid
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.orderflow import Order, OrderItem, Payment, Product
from app.schemas.orderflow import PaymentCreate, RefundRequest
from app.services.state_machine import (
    InvalidStateTransitionError,
    validate_order_transition,
    validate_payment_transition,
)


def _get_order_items(db: Session, order_id: int) -> list[OrderItem]:
    return list(db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all())


def process_simulated_payment(
    db: Session,
    *,
    payload: PaymentCreate,
    idempotency_key: str,
) -> Payment:
    """
    Processes a simulated payment for an order under row-level order locking
    and state-machine enforcement.
    """
    order = db.scalar(
        select(Order).where(Order.id == payload.order_id).with_for_update()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    if order.status in {"cancelled", "refunded", "paid"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot charge order in terminal/paid state '{order.status}'.",
        )

    payment = Payment(
        order_id=order.id,
        provider_ref=f"sim_pay_{uuid.uuid4().hex[:14]}",
        amount_cents=order.total_amount_cents,
        currency=order.currency,
        status="initiated",
        idempotency_key=idempotency_key,
    )
    db.add(payment)
    db.flush()

    try:
        if payload.simulate_outcome == "authorized":
            validate_payment_transition(payment.status, "authorized")
            payment.status = "authorized"
        elif payload.simulate_outcome == "succeeded":
            validate_payment_transition(payment.status, "succeeded")
            validate_order_transition(order.status, "paid")
            payment.status = "succeeded"
            order.status = "paid"
        elif payload.simulate_outcome == "failed":
            validate_payment_transition(payment.status, "failed")
            validate_order_transition(order.status, "failed")
            payment.status = "failed"
            order.status = "failed"
            # Release reserved stock on failed payment
            for item in _get_order_items(db, order.id):
                prod = db.scalar(
                    select(Product).where(Product.id == item.product_id).with_for_update()
                )
                if prod:
                    prod.stock_quantity += item.quantity
                    prod.version += 1
    except InvalidStateTransitionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    db.commit()
    db.refresh(payment)
    return payment


def refund_simulated_payment(
    db: Session,
    *,
    payment_id: int,
    payload: RefundRequest,
) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")

    order = db.scalar(
        select(Order).where(Order.id == payment.order_id).with_for_update()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Associated order not found.")

    try:
        validate_payment_transition(payment.status, "refunded")
        validate_order_transition(order.status, "refunded")
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    payment.status = "refunded"
    order.status = "refunded"

    # Restock items upon refund
    for item in _get_order_items(db, order.id):
        prod = db.scalar(select(Product).where(Product.id == item.product_id).with_for_update())
        if prod:
            prod.stock_quantity += item.quantity
            prod.version += 1

    db.commit()
    db.refresh(payment)
    return payment