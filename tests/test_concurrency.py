from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from tests.conftest import TestingSessionLocal


def test_concurrent_orders_do_not_oversell_last_item(seed_users_and_product):
    token = seed_users_and_product["customer_token"]
    prod_id = seed_users_and_product["product"].id

    def get_test_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db

    def attempt_order(idx: int) -> int:
        with TestClient(app) as c:
            resp = c.post(
                "/orders/",
                json={"items": [{"product_id": prod_id, "quantity": 1}]},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Idempotency-Key": f"idem-concurrent-{idx}",
                },
            )
            return resp.status_code

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(attempt_order, range(4)))
    finally:
        app.dependency_overrides.clear()

    assert statuses.count(201) == 1
    assert statuses.count(409) == 3