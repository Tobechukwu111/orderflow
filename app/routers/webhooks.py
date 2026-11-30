import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.orderflow import WebhookEvent
from app.schemas.orderflow import (
    WebhookEventOut,
    WebhookPayload,
    WebhookTestPayloadRequest,
    WebhookTestPayloadResponse,
)
from app.security import compute_webhook_signature, verify_webhook_signature
from app.services.webhooks import ingest_webhook_event

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.get("/events", response_model=list[WebhookEventOut])
def list_webhook_events(db: Session = Depends(get_db)):
    return list(db.scalars(select(WebhookEvent).order_by(WebhookEvent.id.desc())).all())


@router.post("/simulate-sign", response_model=WebhookTestPayloadResponse)
def generate_signed_test_webhook(req: WebhookTestPayloadRequest):
    payload_obj = WebhookPayload(
        event_id=req.event_id,
        event_type=req.event_type,
        payment_id=req.payment_id,
        order_id=req.order_id,
        provider_ref=req.provider_ref,
        occurred_at=req.occurred_at or datetime.now(timezone.utc),
        data={"simulated": True},
    )
    payload_dict = payload_obj.model_dump(mode="json")
    raw_body = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
    sig = compute_webhook_signature(raw_body)
    if req.tamper_signature:
        sig = "invalid_tampered_signature_0000"
    return WebhookTestPayloadResponse(
        payload=payload_dict,
        raw_body=raw_body.decode("utf-8"),
        signature=sig,
    )


@router.post("/provider", response_model=WebhookEventOut, status_code=status.HTTP_202_ACCEPTED)
async def receive_provider_webhook(
    request: Request,
    x_signature: str | None = Header(default=None, alias="X-Signature"),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    sig_valid = verify_webhook_signature(raw_body, x_signature, settings.webhook_secret)

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
        payload = WebhookPayload.model_validate(parsed)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Malformed webhook payload: {exc}",
        )

    event = ingest_webhook_event(
        db,
        payload=payload,
        signature_valid=sig_valid,
        raw_error=None if sig_valid else "HMAC signature mismatch.",
    )
    if not sig_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"message": "Invalid X-Signature header.", "event_id": event.event_id},
        )
    return event