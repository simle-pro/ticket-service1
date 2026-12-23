"""Contract checks against a REAL booking-service (TZ 4.3 / section 5).

Skipped unless LIVE_BOOKING_URL is set:
    LIVE_BOOKING_URL=http://host:8000 TEAM_TOKEN=... scripts/test.sh tests/test_live_booking.py
The real /test/reset also calls payment-service /internal/reset at its own PAYMENT_SERVICE_URL;
that call may be unreachable from here, so only the booking-side result is relied upon.
"""

import asyncio
import os
import re
import uuid

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from tests.fake_gateway import FakeGateway
from tests.helpers import payments

LIVE = os.environ.get("LIVE_BOOKING_URL", "").rstrip("/")
TOKEN = os.environ.get("TEAM_TOKEN", "")

pytestmark = pytest.mark.skipif(not LIVE or not TOKEN, reason="LIVE_BOOKING_URL and TEAM_TOKEN are not set")

H = {"X-Team-Token": TOKEN}
ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")


async def reset(seats: int = 20, hold_seconds: float = 300) -> None:
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as c:
        assert (await c.post("/test/reset", json={"seats": seats, "hold_seconds": hold_seconds})).status_code == 401
        r = await c.post("/test/reset", json={"seats": seats, "hold_seconds": hold_seconds}, headers=H)
        assert r.status_code == 200, r.text


async def book(seat_id: int) -> dict:
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as c:
        r = await c.post("/bookings", json={"seat_id": seat_id})
    assert r.status_code == 201, r.text
    return r.json()


async def public_get(bid: str) -> dict:
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as c:
        r = await c.get(f"/bookings/{bid}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def gateway():
    return FakeGateway(token=TOKEN)


@pytest.fixture
async def client(gateway):
    settings = Settings(
        team_token=TOKEN,
        payment_database_url=os.environ.get(
            "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/payment_test"
        ),
        booking_service_url=LIVE,
        payment_url="http://gateway.fake",
        reconcile_enabled=False,
    )
    app = create_app(settings, gateway_transport=gateway)  # real HTTP to the real booking-service
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://payment") as c:
            c.app = app
            yield c


@pytest.fixture
async def svc(client):
    return client.app.state.svc


async def test_internal_get_format_and_token(svc):
    await reset()
    b = await book(15)
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as c:
        assert (await c.get(f"/internal/bookings/{b['id']}")).status_code == 401
        assert (await c.get(f"/internal/bookings/{b['id']}", headers={"X-Team-Token": "wrong"})).status_code == 401
        r = await c.get(f"/internal/bookings/{b['id']}", headers=H)
        assert r.status_code == 200
        assert (await c.get(f"/internal/bookings/{uuid.uuid4()}", headers=H)).status_code == 404
    data = r.json()
    assert set(data) >= {"id", "seat_id", "status", "expires_at"}
    assert data["id"] == b["id"] and data["seat_id"] == 15 and data["status"] == "held"
    assert ISO_Z.match(data["expires_at"]), data["expires_at"]
    assert await svc.booking.get_booking(uuid.UUID(b["id"])) is not None
    assert await svc.booking.get_booking(uuid.uuid4()) is None


async def test_confirm_requires_token():
    await reset()
    b = await book(1)
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as c:
        for path in ("confirm", "mark-refunded"):
            r = await c.post(f"/internal/bookings/{b['id']}/{path}", json={"payment_id": "p-1"})
            assert r.status_code == 401
    assert (await public_get(b["id"]))["status"] == "held"


async def test_confirm_table(svc):
    await reset()
    p1, p2 = uuid.uuid4(), uuid.uuid4()
    b = await book(3)
    bid = uuid.UUID(b["id"])
    assert await svc.booking.confirm(bid, p1) == "paid"
    assert (await public_get(b["id"]))["status"] == "paid"
    assert await svc.booking.confirm(bid, p1) == "paid"  # idempotent
    assert await svc.booking.confirm(bid, p2) == "refund_required"  # paid by another payment
    assert (await public_get(b["id"]))["status"] == "paid"
    assert await svc.booking.confirm(uuid.uuid4(), p1) == "not_found"


async def test_confirm_after_expiry_and_mark_refunded(svc):
    await reset(hold_seconds=1)
    b = await book(4)
    bid = uuid.UUID(b["id"])
    await asyncio.sleep(2.5)
    assert (await svc.booking.get_booking(bid))["status"] == "expired"
    assert await svc.booking.confirm(bid, uuid.uuid4()) == "refund_required"
    assert await svc.booking.mark_refunded(bid, uuid.uuid4()) == "ok"
    assert (await public_get(b["id"]))["status"] == "refunded"
    assert await svc.booking.mark_refunded(uuid.uuid4(), uuid.uuid4()) == "not_found"
    # mark-refunded must not touch a paid booking
    await reset()
    paid = await book(5)
    assert await svc.booking.confirm(uuid.UUID(paid["id"]), uuid.uuid4()) == "paid"
    assert await svc.booking.mark_refunded(uuid.UUID(paid["id"]), uuid.uuid4()) == "ok"
    assert (await public_get(paid["id"]))["status"] == "paid"
    # the seat of an expired booking is bookable again
    await reset(hold_seconds=1)
    await book(6)
    await asyncio.sleep(2.5)
    await book(6)


async def test_full_pay_webhook_paid_flow(client, gateway, svc):
    await reset()
    b = await book(7)
    r = await client.post(f"/bookings/{b['id']}/pay")
    assert r.status_code == 202
    assert r.json()["id"] == b["id"] and r.json()["status"] == "held"
    [p] = await payments(svc, uuid.UUID(b["id"]))
    gateway.set_status(p.external_payment_id, "succeeded")
    body = {"payment_id": p.external_payment_id, "order_id": b["id"], "status": "succeeded"}
    assert (await client.post("/webhooks/payment", json=body)).status_code == 401
    for _ in range(3):
        assert (await client.post("/webhooks/payment", json=body, headers=H)).status_code == 200
    [p] = await payments(svc, uuid.UUID(b["id"]))
    assert p.status == "succeeded" and p.counted
    assert (await public_get(b["id"]))["status"] == "paid"
    assert gateway.create_calls == 1 and gateway.refund_calls == []
    assert (await client.post(f"/bookings/{b['id']}/pay")).status_code == 409


async def test_expiry_then_succeeded_webhook_refunds(client, gateway, svc):
    await reset(hold_seconds=2)
    b = await book(8)
    assert (await client.post(f"/bookings/{b['id']}/pay")).status_code == 202
    [p] = await payments(svc, uuid.UUID(b["id"]))
    await asyncio.sleep(3)
    gateway.set_status(p.external_payment_id, "succeeded")
    body = {"payment_id": p.external_payment_id, "order_id": b["id"], "status": "succeeded"}
    assert (await client.post("/webhooks/payment", json=body, headers=H)).status_code == 200
    [p] = await payments(svc, uuid.UUID(b["id"]))
    assert p.status == "refunded" and p.booking_marked_refunded and not p.counted
    assert gateway.refund_calls == [p.external_payment_id]
    assert (await public_get(b["id"]))["status"] == "refunded"
    assert (await client.post(f"/bookings/{b['id']}/pay")).status_code == 409


async def test_checkout_code_is_required_before_charging(client, gateway, svc):
    await reset()
    async with httpx.AsyncClient(base_url=LIVE, timeout=30) as booking:
        res = await booking.post("/internal/bookings", headers=H, json={"seat_id": 9, "film_id": 2})
    assert res.status_code == 201
    ticket = res.json()
    code = ticket["payment_code"]
    assert re.fullmatch(r"[0-9]{10}", code)
    bid = uuid.UUID(ticket["id"])
    public = await public_get(str(bid))
    assert public["status"] == "held" and "payment_code" not in public
    assert (await svc.booking.get_booking(bid))["requires_code"] is True
    url = f"/bookings/{bid}/pay"
    assert (await client.post(url, json={"code": code})).status_code == 401
    wrong = f"{(int(code) + 1) % 10_000_000_000:010}"
    assert (await client.post(url, headers=H, json={"code": wrong})).status_code == 403
    assert gateway.create_calls == 0
    gateway.auto_status = "succeeded"
    assert (await client.post(url, headers=H, json={"code": code})).status_code == 202
    assert (await public_get(str(bid)))["status"] == "paid"
    assert (await client.post(url, headers=H, json={"code": code})).status_code == 409
    assert gateway.create_calls == 1
    [payment] = await payments(svc, bid)
    assert payment.counted and not payment.is_demo


async def test_300_buyers_one_seat_one_demo_debit(client, svc, gateway):
    """Independent guest IDs contend for one actual seat in an isolated integration stack."""
    await reset()
    svc.settings.payment_demo = True
    buyers = 300
    ready = asyncio.Barrier(buyers)
    async with httpx.AsyncClient(
        base_url=LIVE, headers=H, timeout=30, limits=httpx.Limits(max_connections=buyers)
    ) as hall:
        async def buy(user_id):
            await ready.wait()
            response = await hall.post("/internal/bookings", json={"seat_id": 12, "film_id": 2})
            if response.status_code == 409:
                return None
            assert response.status_code == 201, response.text
            ticket = response.json()
            pay = await client.post(
                f"/bookings/{ticket['id']}/pay",
                headers=H, json={"code": ticket["payment_code"], "user_id": str(user_id)},
            )
            assert pay.status_code == 202, pay.text
            return user_id, ticket["id"]

        results = await asyncio.gather(*(buy(uuid.uuid4()) for _ in range(buyers)))

    assert results.count(None) == buyers - 1
    [(winner, booking_id)] = [result for result in results if result is not None]
    assert (await public_get(booking_id))["status"] == "paid"
    [payment] = await payments(svc)
    assert payment.counted and payment.wallet_id == winner and payment.amount == 100
    assert (await client.get(f"/internal/wallets/{winner}", headers=H)).json()["balance"] == 400
    receipt = (await client.get(f"/internal/bookings/{booking_id}/payment-status", headers=H)).json()["receipt"]
    assert receipt["payment_id"] == str(payment.id) and receipt["amount"] == 100
    assert gateway.create_calls == 0
