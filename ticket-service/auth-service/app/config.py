from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    team_token: str
    auth_database_url: str = Field(validation_alias=AliasChoices("AUTH_DATABASE_URL", "DATABASE_URL"))
    auth_secret: str = Field(min_length=32)  # HS256 key for login tokens
    token_ttl_hours: int = Field(default=168, gt=0)

    # created (or re-promoted) on every start; the password of an existing user is never overwritten
    admin_username: str = ""
    admin_password: str = ""

    booking_service_url: str = "http://booking-service:8000"
    payment_service_url: str = "http://payment-service:8000"
    # /pay may take up to 25 s inside payment-service
    booking_timeout_seconds: float = 10
    payment_timeout_seconds: float = 30

    # a buyer may cancel a paid ticket this long after payment (an unpaid hold: any time)
    cancel_window_seconds: int = Field(default=1200, ge=0)
    # unfinished cancels (refund not done because payment-service was down) are retried this often
    cancel_retry_seconds: float = Field(default=10, gt=0)

    db_pool_size: int = 10
    db_max_overflow: int = 10
