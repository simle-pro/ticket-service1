"""Settings of payment-service. Every value comes from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # shared secret for X-Team-Token (incoming webhook / internal calls and outgoing calls)
    team_token: str = ""

    payment_database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@db:5432/payment_db",
        validation_alias=AliasChoices("PAYMENT_DATABASE_URL", "DATABASE_URL"),
    )
    booking_service_url: str = "http://booking-service:8000"
    payment_url: str = ""  # external payment gateway of the teacher
    payment_amount: int = 100

    # HTTP: every single request is limited to 2 * http_timeout_seconds in total (+3 s for log writes).
    # /pay  = booking check (<=13 s) + external part (pay_external_budget_seconds)  < 30 s (rule 6)
    # webhook = booking check (<=13 s) + processing (webhook_budget_seconds)        < 30 s
    http_timeout_seconds: float = 5.0
    pay_external_budget_seconds: float = 12.0
    webhook_budget_seconds: float = 14.0

    # reconciliation (rules 6 and 7)
    reconcile_enabled: bool = True
    reconcile_interval_seconds: float = 5.0
    reconcile_after_seconds: float = 10.0
    creating_fail_after_seconds: float = 30.0

    # database
    # one worker by default: payment_db shares the postgres container (max_connections=100) with booking_db
    db_pool_size: int = 20
    db_max_overflow: int = 20
    lock_timeout_ms: int = 15000


@lru_cache
def get_settings() -> Settings:
    return Settings()
