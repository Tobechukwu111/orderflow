import hashlib
import json
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.orderflow import IdempotencyRecord


def compute_request_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def acquire_idempotency_record(
    db: Session,
    *,
    idempotency_key: str,
    endpoint: str,
    payload: dict,
) -> tuple[IdempotencyRecord | None, tuple[int, dict | list] | None]:
    """
    Attempts to acquire an idempotency execution slot.
    Returns `(record_to_complete, None)` if caller should execute,
    or `(None, (status_code, response_body))` if a completed response already exists.
    Raises HTTP 409 on payload mismatch or in-flight duplicate lock.
    """
    if not idempotency_key or len(idempotency_key.strip()) < 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key header must be at least 4 characters long.",
        )

    req_hash = compute_request_hash(payload)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.idempotency_ttl_hours)

    stmt = (
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.idempotency_key == idempotency_key,
            IdempotencyRecord.endpoint == endpoint,
        )
        .with_for_update()
    )
    existing = db.scalar(stmt)

    if existing:
        if existing.request_hash != req_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key reuse detected with a different request payload.",
            )
        if existing.response_status is not None and existing.response_body is not None:
            return None, (existing.response_status, existing.response_body)
        if existing.locked_at is not None and (now - existing.locked_at) < timedelta(seconds=30):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Request with this Idempotency-Key is currently in progress.",
            )
        existing.locked_at = now
        existing.expires_at = expires_at
        db.flush()
        return existing, None

    record = IdempotencyRecord(
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        request_hash=req_hash,
        locked_at=now,
        expires_at=expires_at,
    )
    db.add(record)
    try:
        db.flush()
        return record, None
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent request with identical Idempotency-Key.",
        )


def finalize_idempotency_record(
    db: Session,
    record: IdempotencyRecord | None,
    *,
    status_code: int,
    response_body: dict | list,
) -> None:
    if record is None:
        return
    record.response_status = status_code
    record.response_body = response_body
    record.locked_at = None
    db.flush()
