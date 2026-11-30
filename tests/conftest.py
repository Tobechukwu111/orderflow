import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.orderflow import Product, User
from app.security import create_signed_token, generate_api_key, hash_password

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", settings.database_url)

test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)


@pytest.fixture(scope="function", autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture()
def db_session() -> Session:
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session: Session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def seed_users_and_product(db_session: Session):
    merchant = User(
        email="merchant@test.local",
        password_hash=hash_password("SecretPass123"),
        role="merchant",
        api_key=generate_api_key(),
        is_active=True,
    )
    customer = User(
        email="customer@test.local",
        password_hash=hash_password("SecretPass123"),
        role="customer",
        api_key=generate_api_key(),
        is_active=True,
    )
    db_session.add_all([merchant, customer])
    db_session.flush()

    product = Product(
        sku="SKU-LIMITED-1",
        name="Limited Test Item",
        description="Sim item",
        price_cents=5000,
        currency="USD",
        stock_quantity=1,
    )
    db_session.add(product)
    db_session.commit()

    return {
        "merchant": merchant,
        "customer": customer,
        "product": product,
        "customer_token": create_signed_token(customer.id, customer.role),
        "merchant_token": create_signed_token(merchant.id, merchant.role),
    }
