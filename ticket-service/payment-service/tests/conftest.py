import os

import httpx
import pytest

from app.config import Settings
from app.main import create_app

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/payment_test"
)
TOKEN = "test-team-token"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        team_token=TOKEN,
        payment_database_url=TEST_DB,
        booking_service_url="http://booking.mock",
        payment_url="http://gateway.fake",
        reconcile_enabled=False,
    )


@pytest.fixture
async def client(settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://payment"
        ) as c:
            c.app = app
            yield c
