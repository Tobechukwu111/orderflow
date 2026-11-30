import pytest

from app.services.state_machine import (
    InvalidStateTransitionError,
    validate_order_transition,
    validate_payment_transition,
)


def test_valid_order_and_payment_transitions():
    validate_order_transition("pending", "paid")
    validate_order_transition("paid", "refunded")
    validate_order_transition("pending", "cancelled")

    validate_payment_transition("initiated", "authorized")
    validate_payment_transition("authorized", "succeeded")
    validate_payment_transition("succeeded", "refunded")


def test_invalid_order_transitions_raise():
    with pytest.raises(InvalidStateTransitionError):
        validate_order_transition("cancelled", "paid")
    with pytest.raises(InvalidStateTransitionError):
        validate_order_transition("pending", "refunded")
    with pytest.raises(InvalidStateTransitionError):
        validate_order_transition("refunded", "paid")


def test_invalid_payment_transitions_raise():
    with pytest.raises(InvalidStateTransitionError):
        validate_payment_transition("failed", "refunded")
    with pytest.raises(InvalidStateTransitionError):
        validate_payment_transition("refunded", "succeeded")


def test_cannot_pay_cancelled_order_via_api(client, seed_users_and_product):
    headers = {"Authorization": f"Bearer {seed_users_and_product['customer_token']}"}
    prod_id = seed_users_and_product["product"].id

    order_resp = client.post(
        "/orders/",
        json={"items": [{"product_id": prod_id, "quantity": 1}], "currency": "USD"},
        headers=headers,
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]

    cancel_resp = client.patch(
        f"/orders/{order_id}/status",
        json={"status": "cancelled"},
        headers=headers,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    pay_resp = client.post(
        "/payments/",
        json={"order_id": order_id, "simulate_outcome": "succeeded"},
        headers={**headers, "Idempotency-Key": "idem-pay-cancelled-order-1"},
    )
    assert pay_resp.status_code == 409
