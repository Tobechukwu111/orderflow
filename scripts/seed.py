from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from app.database import SessionLocal
from app.models.orderflow import Order, OrderItem, Payment, Product, User, WebhookEvent
from app.security import generate_api_key, hash_password


def seed_data() -> None:
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).limit(1)):
            print("OrderFlow database already seeded. Skipping.")
            return

        merchant = User(
            email="merchant@orderflow.sim",
            password_hash=hash_password("MerchantPass123!"),
            role="merchant",
            api_key="of_live_merchant_demo_key_001",
            is_active=True,
        )
        customer = User(
            email="customer@orderflow.sim",
            password_hash=hash_password("CustomerPass123!"),
            role="customer",
            api_key="of_live_customer_demo_key_002",
            is_active=True,
        )
        db.add_all([merchant, customer])
        db.flush()

        products = [
            Product(
                sku="OF-DEV-001",
                name="Mechanical Dev Keyboard (Sim)",
                description="Tactile 75% aluminum keyboard — simulated inventory item.",
                price_cents=14900,
                currency="USD",
                stock_quantity=25,
            ),
            Product(
                sku="OF-HUB-002",
                name="USB-C Thunderbolt Dock (Sim)",
                description="Dual-4K dock with Ethernet — simulated inventory item.",
                price_cents=21900,
                currency="USD",
                stock_quantity=12,
            ),
            Product(
                sku="OF-KIT-003",
                name="Embedded Sensor Kit (Sim)",
                description="Microcontroller + IMU + logic analyzer — simulated item.",
                price_cents=8900,
                currency="USD",
                stock_quantity=40,
            ),
            Product(
                sku="OF-BAG-004",
                name="Weatherproof Tech Pack (Sim)",
                description="24L commuter pack with laptop sleeve — simulated item.",
                price_cents=12500,
                currency="USD",
                stock_quantity=3,
            ),
        ]
        db.add_all(products)
        db.flush()

        now = datetime.now(timezone.utc)

        # Sample paid order
        order1 = Order(
            user_id=customer.id,
            status="paid",
            total_amount_cents=14900,
            currency="USD",
            idempotency_key="idem_seed_order_001",
        )
        db.add(order1)
        db.flush()
        db.add(
            OrderItem(
                order_id=order1.id,
                product_id=products[0].id,
                quantity=1,
                unit_price_cents=products[0].price_cents,
            )
        )
        products[0].stock_quantity -= 1

        pay1 = Payment(
            order_id=order1.id,
            provider_ref="sim_pay_seed_1001",
            amount_cents=14900,
            currency="USD",
            status="succeeded",
            idempotency_key="idem_seed_pay_001",
        )
        db.add(pay1)

        # Sample pending order
        order2 = Order(
            user_id=customer.id,
            status="pending",
            total_amount_cents=8900,
            currency="USD",
            idempotency_key="idem_seed_order_002",
        )
        db.add(order2)
        db.flush()
        db.add(
            OrderItem(
                order_id=order2.id,
                product_id=products[2].id,
                quantity=1,
                unit_price_cents=products[2].price_cents,
            )
        )
        products[2].stock_quantity -= 1

        # Sample webhook history
        db.add_all(
            [
                WebhookEvent(
                    event_id="evt_sim_seed_001",
                    event_type="payment.succeeded",
                    payload_json={"event_id": "evt_sim_seed_001", "provider_ref": "sim_pay_seed_1001"},
                    signature_valid=True,
                    processing_status="processed",
                    attempts=1,
                    occurred_at=now - timedelta(minutes=15),
                    processed_at=now - timedelta(minutes=15),
                ),
                WebhookEvent(
                    event_id="evt_sim_seed_001_dup",
                    event_type="payment.succeeded",
                    payload_json={"event_id": "evt_sim_seed_001_dup", "provider_ref": "sim_pay_seed_1001"},
                    signature_valid=True,
                    processing_status="ignored_out_of_order",
                    attempts=1,
                    error_message="Cannot transition payment from 'succeeded' to 'succeeded' or duplicate terminal state.",
                    occurred_at=now - timedelta(minutes=10),
                    processed_at=now - timedelta(minutes=10),
                ),
            ]
        )

        db.commit()
        print("Seeded OrderFlow users, products, orders, payments, and webhook events.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_data()
