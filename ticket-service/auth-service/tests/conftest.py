import os

import httpx
import pytest
from sqlalchemy import text

from app.config import Settings
from app.db import Base, make_engine
from app.main import create_app
from tests.fakes import TOKEN, FakeHall, FakePayments

ADMIN = ("boss", "boss-password-1")


def settings(**kw) -> Settings:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("run tests with scripts/test.sh (needs PostgreSQL)")
    values = {
        "team_token": TOKEN,
        "auth_database_url": url,
        "auth_secret": "x" * 40,
        "admin_username": ADMIN[0],
        "admin_password": ADMIN[1],
    }
    return Settings(**{**values, **kw})


@pytest.fixture
async def clean_db():
    engine = make_engine(settings().auth_database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
def hall() -> FakeHall:
    return FakeHall()


@pytest.fixture
def pay(hall) -> FakePayments:
    return FakePayments(hall)


@pytest.fixture
async def app(clean_db, hall, pay):
    application = create_app(settings(), httpx.MockTransport(hall), httpx.MockTransport(pay))
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def signup(client, name: str, password: str = "password-123") -> dict[str, str]:
    r = await client.post("/api/auth/register", json={"username": name, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def login(client, name: str, password: str) -> dict[str, str]:
    r = await client.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def truncate(app) -> None:
    async with app.state.svc.engine.begin() as conn:
        await conn.execute(text("TRUNCATE user_bookings CASCADE"))
