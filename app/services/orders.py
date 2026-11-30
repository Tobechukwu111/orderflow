from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.orderflow import Order, OrderItem, Product, User
from app.schemas.orderflow import OrderCreate, OrderStatusUpdate
from app.services.state_machine import InvalidStateTransitionError, validate_order_transition


def create_order_with_stock_lock(
    db: Session,
    *,
    user: User,
    payload: OrderCreate,
    idempotency_key: str | None = None,
) -> Order:
    """
    Creates an order inside a single transaction while locking product rows
    in deterministic ID order (`SELECT ... FOR UPDATE`) to prevent overselling.
    """
    aggregated_qty: dict[int, int] = {}
    for item in payload.items:
        aggregated_qty[item.product_id] = aggregated_qty.get(item.product_id, 0) + item.quantity

    sorted_product_ids = sorted(aggregated_qty.keys())
    locked_products = list(
        db.scalars(
            select(Product)
            .where(Product.id.in_(sorted_product_ids))
            .order_by(Product.id.asc())
            .with_for_update()
        ).all()
    )

    product_map = {p.id: p for p in locked_products}
    for pid in sorted_product_ids:
        if pid not in product_map:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product with id={pid} not found.",
            )
        prod = product_map[pid]
        needed = aggregated_qty[pid]
        if prod.stock_quantity < needed:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for SKU '{prod.sku}': requested {needed}, available {prod.stock_quantity}.",
            )

    total_cents = 0
    order = Order(
        user_id=user.id,
        status="pending",
        total_amount_cents=0,
        currency=payload.currency.upper(),
        idempotency_key=idempotency_key,
    )
    db.add(order)
    db.flush()

    for item in payload.items:
        prod = product_map[item.product_id]
        prod.stock_quantity -= item.quantity
        prod.version += 1
        line_total = prod.price_cents * item.quantity
        total_cents += line_total
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=prod.id,
                quantity=item.quantity,
                unit_price_cents=prod.price_cents,
            )
        )

    order.total_amount_cents = total_cents
    db.commit()

    return db.scalar(
        select(Order).options(joinedload(Order.items)).where(Order.id == order.id)
    )


def transition_order_status(db: Session, order_id: int, payload: OrderStatusUpdate) -> Order:
    order = db.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    try:
        validate_order_transition(order.status, payload.status)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    # Restore stock if pending order is cancelled or failed
    if order.status == "pending" and payload.status in {"cancelled", "failed"}:
        items = list(db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all())
        for item in items:
            prod = db.scalar(
                select(Product).where(Product.id == item.product_id).with_for_update()
            )
            if prod:
                prod.stock_quantity += item.quantity
                prod.version += 1

    order.status = payload.status
    db.commit()
    db.refresh(order)
    return order
