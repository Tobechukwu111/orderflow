# OrderFlow — Simulated Payment & Order Operations Platform

A production-structured **OrderFlow** backend and operational dashboard built with **FastAPI**, **Pydantic v2**, **SQLAlchemy 2.0**, **Alembic**, **PostgreSQL**, **pytest**, **Docker**, and **Streamlit**.

> **Important Simulation Disclaimer:** All payment processing, refunds, and provider webhooks in OrderFlow are **realistic local simulations**. No real money, cards, or bank accounts are involved.

## Architectural Trade-Offs & Design Decisions

### 1. Row-Level Locking (`SELECT ... FOR UPDATE`) for Stock & Order Integrity

When two customers concurrently order the last unit of a product, naive read-then-write checks suffer from race conditions and overselling.

- **Approach:** Order creation opens a database transaction and acquires row locks (`SELECT ... FOR UPDATE`) on the target `products` rows ordered by `product.id` (deterministic lock ordering avoids deadlocks across multi-item orders).
- **Trade-off:** Pessimistic locking serializes contention on hot SKUs, reducing peak write throughput on popular items, in exchange for strict stock accuracy without retry storms.

### 2. Idempotency Keys (`idempotency_records`)

Network retries, timeouts, and double-clicks can resend payment requests with the same `Idempotency-Key`.

- **Approach:** Each request stores `(idempotency_key, endpoint, request_hash, response_status, response_body, locked_at, expires_at)`. A canonical SHA-256 hash of the request payload detects key reuse with a _different_ body (`409 Conflict`). Concurrent identical requests see an active lock (`locked_at` within window) and return `409` or replay the cached response once completed.
- **Trade-off:** Requires extra storage and periodic cleanup of expired records, but prevents duplicate charges safely.

### 3. Explicit Order & Payment State Machines (`services/state_machine.py`)

Ad-hoc status updates (`order.status = "paid"`) allow impossible states such as paying a cancelled order or refunding a failed payment.

- **Approach:** Allowed transitions are explicitly declared in `ORDER_TRANSITIONS` and `PAYMENT_TRANSITIONS`, raising domain `InvalidStateTransitionError` mapped to HTTP `409`/`400`.
- **Trade-off:** Slightly more verbose state updates, but guarantees auditability and domain invariants.

### 4. Webhook Signature Verification, Deduplication & Out-of-Order Handling

Webhooks can arrive duplicated, with forged signatures, out of sequence, or before local entities finish committing.

- **Approach:** Every webhook verifies HMAC-SHA256 (`X-Signature`) against `WEBHOOK_SECRET` (`401` on mismatch), deduplicates by unique `event_id` (`ignored_duplicate`), checks event ordering against current payment/order state (`ignored_out_of_order`), and logs every outcome in `webhook_events`.
- **Trade-off:** Out-of-order stale events are safely ignored rather than rolling back newer terminal states; production systems can pair this with a background retry worker for transient missing-entity cases.

## Project Structure

```text
orderflow/
├── alembic/          # Database migrations
├── app/              # FastAPI app, models, schemas, services, security, routes
├── frontend/         # Streamlit operations & simulation dashboard (app.py)
├── scripts/          # Seed script (seed.py)
├── tests/            # Pytest suite for concurrency, idempotency, state machine & webhooks
├── .env.example      # Example environment configuration
├── alembic.ini       # Alembic config
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
└── requirements.txt
```

uv sync
cp .env.example .env

uv run alembic upgrade head
uv run python -m scripts.seed

uv run uvicorn app.main:app --reload

# In a second terminal:

uv run streamlit run frontend/app.py

python -m venv .venv

# Windows PowerShell:

.venv\Scripts\Activate.ps1

# macOS/Linux:

source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

alembic upgrade head
python -m scripts.seed

uvicorn app.main:app --reload

# In a second terminal:

streamlit run frontend/app.py

docker compose up --build

pytest -v

# Or with uv:

uv run pytest -v
