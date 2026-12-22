from pydantic import AliasChoices, AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(populate_by_name=True)

    booking_database_url: SecretStr = Field(
        validation_alias=AliasChoices("BOOKING_DATABASE_URL", "DATABASE_URL")
    )
    team_token: SecretStr
    payment_service_url: AnyHttpUrl
    hold_seconds: int = Field(default=300, gt=0, le=2_147_483_647)
    ticket_seconds: int = Field(default=10_800, ge=0, le=2_147_483_647)

    @field_validator("team_token")
    @classmethod
    def valid_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value()
        if not token or not token.isascii() or not token.isprintable() or token != token.strip():
            raise ValueError("TEAM_TOKEN must be a nonempty ASCII header value")
        return value

    @property
    def dsn(self) -> str:
        return self.booking_database_url.get_secret_value().replace(
            "postgresql+asyncpg://", "postgresql://", 1
        )
