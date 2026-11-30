from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://orderflow:orderflow@localhost:5432/orderflow_db"
    secret_key: str = "dev-super-secret-jwt-key-change-in-production"
    webhook_secret: str = "whsec_sim_orderflow_secret_key_2026"
    idempotency_ttl_hours: int = 24
    api_base_url: str = "http://127.0.0.1:8000"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
