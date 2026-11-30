from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.orderflow import Order, User
from app.schemas.orderflow import OrderCreate, OrderOut, OrderStatusUpdate
from app.security import get_current_user
from app.services.idempotency import acquire_idempotency_record, finalize_idempotency_record
from app.services.orders import create_order_with_stock_lock, transition_order_status

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.get("/", response_model=list[OrderOut])
def list_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Order).options(joinedload(Order.items)).order_by(Order.id.desc())
    if current_user.role == "customer":
        stmt = stmt.where(Order.user_id == current_user.id)
    return list(db.scalars(stmt).unique().all())


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = db.scalar(select(Order).options(joinedload(Order.items)).where(Order.id == order_id))
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if current_user.role == "customer" and order.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this order.")
    return order


@router.post("/", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    idem_record = None
    if idempotency_key:
        idem_record, cached = acquire_idempotency_record(
            db,
            idempotency_key=idempotency_key,
            endpoint="POST /orders/",
            payload=payload.model_dump(),
        )
        if cached:
            status_code, body = cached
            if status_code != 201:
                raise HTTPException(status_code=status_code, detail=body)
            return OrderOut.model_validate(body)

    order = create_order_with_stock_lock(
        db, user=current_user, payload=payload, idempotency_key=idempotency_key
    )
    serialized = OrderOut.model_validate(order).model_dump(mode="json")

    if idem_record:
        finalize_idempotency_record(db, idem_record, status_code=201, response_body=serialized)
        db.commit()

    return order


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if current_user.role == "customer" and order.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to update this order.")
    return transition_order_status(db, order_id, payload)
