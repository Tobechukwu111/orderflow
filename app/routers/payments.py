from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.orderflow import IdempotencyRecord, Payment, User
from app.schemas.orderflow import IdempotencyRecordOut, PaymentCreate, PaymentOut, RefundRequest
from app.security import get_current_user
from app.services.idempotency import acquire_idempotency_record, finalize_idempotency_record
from app.services.payments import process_simulated_payment, refund_simulated_payment

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.get("/", response_model=list[PaymentOut])
def list_payments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list(db.scalars(select(Payment).order_by(Payment.id.desc())).all())


@router.get("/idempotency-records", response_model=list[IdempotencyRecordOut])
def list_idempotency_records(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list(db.scalars(select(IdempotencyRecord).order_by(IdempotencyRecord.id.desc())).all())


@router.post("/", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def create_payment(
    payload: PaymentCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    idem_record, cached = acquire_idempotency_record(
        db,
        idempotency_key=idempotency_key,
        endpoint="POST /payments/",
        payload=payload.model_dump(),
    )
    if cached:
        status_code, body = cached
        if status_code != 201:
            raise HTTPException(status_code=status_code, detail=body)
        return PaymentOut.model_validate(body)

    payment = process_simulated_payment(db, payload=payload, idempotency_key=idempotency_key)
    serialized = PaymentOut.model_validate(payment).model_dump(mode="json")

    finalize_idempotency_record(db, idem_record, status_code=201, response_body=serialized)
    db.commit()
    return payment


@router.post("/{payment_id}/refund", response_model=PaymentOut)
def refund_payment(
    payment_id: int,
    payload: RefundRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    idem_record, cached = acquire_idempotency_record(
        db,
        idempotency_key=idempotency_key,
        endpoint=f"POST /payments/{payment_id}/refund",
        payload=payload.model_dump(),
    )
    if cached:
        status_code, body = cached
        if status_code != 200:
            raise HTTPException(status_code=status_code, detail=body)
        return PaymentOut.model_validate(body)

    payment = refund_simulated_payment(db, payment_id=payment_id, payload=payload)
    serialized = PaymentOut.model_validate(payment).model_dump(mode="json")

    finalize_idempotency_record(db, idem_record, status_code=200, response_body=serialized)
    db.commit()
    return payment
