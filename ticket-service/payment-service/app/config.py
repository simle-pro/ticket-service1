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
    payment_amount: int = Field(default=100, gt=0, le=2_147_483_647)
    payment_demo: bool = False

    # HTTP: every single request is limited to 2 * http_timeout_seconds in total.
    # Each handler has ONE overall deadline below 30 s (rule 6), see D-P18.
    http_timeout_seconds: float = 5.0
    pay_budget_seconds: float = 25.0      # whole POST /bookings/{id}/pay
    pay_external_budget_seconds: float = 12.0  # its external part (POST/GET /payments)
    webhook_budget_seconds: float = 22.0  # whole webhook between the two log writes (each <= 3 s)

    # reconciliation (rules 6 and 7)
    reconcile_enabled: bool = True
    reconcile_interval_seconds: float = 5.0
    reconcile_after_seconds: float = 10.0
    creating_fail_after_seconds: float = 30.0

    # database
    # One worker by default. Compose shares max_connections=200 with booking and auth.
    db_pool_size: int = 20
    db_max_overflow: int = 20
    log_db_pool_size: int = 10
    log_db_max_overflow: int = 10
    lock_timeout_ms: int = 15000

    @property
    def demo_enabled(self) -> bool:
        # Opting into the demo must never contact a previously configured payment gateway.
        return self.payment_demo


@lru_cache
def get_settings() -> Settings:
    return Settings()
