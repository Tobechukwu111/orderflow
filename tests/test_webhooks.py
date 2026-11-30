import json
from datetime import datetime, timezone

from app.security import compute_webhook_signature


def test_webhook_signature_deduplication_and_out_of_order(client, seed_users_and_product):
    headers = {"Authorization": f"Bearer {seed_users_and_product['customer_token']}"}
    prod_id = seed_users_and_product["product"].id

    order_resp = client.post(
        "/orders/",
        json={"items": [{"product_id": prod_id, "quantity": 1}]},
        headers=headers,
    )
    order_id = order_resp.json()["id"]

    pay_resp = client.post(
        "/payments/",
        json={"order_id": order_id, "simulate_outcome": "authorized"},
        headers={**headers, "Idempotency-Key": "idem-wh-pay-1"},
    )
    payment_id = pay_resp.json()["id"]

    payload = {
        "event_id": "evt_test_001",
        "event_type": "payment.succeeded",
        "payment_id": payment_id,
        "order_id": order_id,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "data": {},
    }
    raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    # 1. Invalid signature -> 401
    bad_resp = client.post(
        "/webhooks/provider",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Signature": "wrong_sig"},
    )
    assert bad_resp.status_code == 401

    # 2. Valid signature -> 202 processed
    valid_sig = compute_webhook_signature(raw_body)
    ok_resp = client.post(
        "/webhooks/provider",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Signature": valid_sig},
    )
    assert ok_resp.status_code == 202
    assert ok_resp.json()["processing_status"] == "processed"

    # 3. Duplicate event_id -> ignored_duplicate
    dup_resp = client.post(
        "/webhooks/provider",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Signature": valid_sig},
    )
    assert dup_resp.status_code == 202
    assert dup_resp.json()["processing_status"] == "ignored_duplicate"

    # 4. Out-of-order stale authorized event after succeeded -> ignored_out_of_order
    stale_payload = {
        "event_id": "evt_test_stale_002",
        "event_type": "payment.authorized",
        "payment_id": payment_id,
        "order_id": order_id,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "data": {},
    }
    stale_raw = json.dumps(stale_payload, separators=(",", ":")).encode("utf-8")
    stale_sig = compute_webhook_signature(stale_raw)
    stale_resp = client.post(
        "/webhooks/provider",
        content=stale_raw,
        headers={"Content-Type": "application/json", "X-Signature": stale_sig},
    )
    assert stale_resp.status_code == 202
    assert stale_resp.json()["processing_status"] == "ignored_out_of_order"
