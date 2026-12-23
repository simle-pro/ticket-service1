import asyncio
import os
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import Settings
from app.main import create_app
from tests.fake_gateway import FakeGateway
from tests.mock_booking import MockBooking

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/payment_test"
)
TOKEN = "test-team-token"
ROOT = Path(__file__).resolve().parent.parent


async def _recreate_schema() -> None:
    engine = create_async_engine(TEST_DB)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    """Fresh schema built by the real alembic migration (the same one the container runs)."""
    asyncio.run(_recreate_schema())
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = TEST_DB
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
async def clean_tables(migrated_db):
    engine = create_async_engine(TEST_DB)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE payments, demo_top_ups, demo_wallets, webhook_log, outgoing_log RESTART IDENTITY"))
    await engine.dispose()
    yield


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
def gateway() -> FakeGateway:
    return FakeGateway(token=TOKEN)


@pytest.fixture
def booking() -> MockBooking:
    return MockBooking(token=TOKEN)


@pytest.fixture
async def svc(client):
    return client.app.state.svc


@pytest.fixture
async def client(settings, gateway, booking):
    app = create_app(settings, gateway_transport=gateway, booking_transport=booking.transport())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://payment"
        ) as c:
            c.app = app
            yield c
