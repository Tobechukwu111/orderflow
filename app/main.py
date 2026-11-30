from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import auth, orders, payments, products, webhooks

app = FastAPI(
    title="OrderFlow — Simulated Payment & Order Engine",
    version="1.0.0",
    description="Transactional orders, idempotent payments, state machine, and signed webhook simulation (no real money).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(products.router)
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(webhooks.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok", "mode": "simulation_only"}
