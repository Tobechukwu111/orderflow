def test_payment_idempotency_replay_and_payload_mismatch(client, seed_users_and_product):
    headers = {"Authorization": f"Bearer {seed_users_and_product['customer_token']}"}
    prod_id = seed_users_and_product["product"].id

    # Create two orders
    o1 = client.post(
        "/orders/",
        json={"items": [{"product_id": prod_id, "quantity": 1}]},
        headers={**headers, "Idempotency-Key": "idem-order-a"},
    )
    assert o1.status_code == 201
    order1_id = o1.json()["id"]

    # Restock for second test order
    from app.models.orderflow import Product
    # Use merchant to create second product for order 2
    m_headers = {"Authorization": f"Bearer {seed_users_and_product['merchant_token']}"}
    p2 = client.post(
        "/products/",
        json={"sku": "SKU-IDEM-2", "name": "Second Item", "price_cents": 2500, "currency": "USD", "stock_quantity": 5},
        headers=m_headers,
    )
    o2 = client.post(
        "/orders/",
        json={"items": [{"product_id": p2.json()["id"], "quantity": 1}]},
        headers=headers,
    )
    order2_id = o2.json()["id"]

    idem_key = "idem-payment-unique-001"
    pay_headers = {**headers, "Idempotency-Key": idem_key}

    r1 = client.post("/payments/", json={"order_id": order1_id, "simulate_outcome": "succeeded"}, headers=pay_headers)
    assert r1.status_code == 201
    first_payment = r1.json()

    # Exact retry with same Idempotency-Key and same payload returns identical response
    r2 = client.post("/payments/", json={"order_id": order1_id, "simulate_outcome": "succeeded"}, headers=pay_headers)
    assert r2.status_code == 201
    assert r2.json()["id"] == first_payment["id"]
    assert r2.json()["provider_ref"] == first_payment["provider_ref"]

    # Reusing same Idempotency-Key with different payload is rejected with 409
    r3 = client.post("/payments/", json={"order_id": order2_id, "simulate_outcome": "succeeded"}, headers=pay_headers)
    assert r3.status_code == 409
