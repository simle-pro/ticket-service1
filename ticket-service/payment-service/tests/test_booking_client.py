"""Booking client against the contract mock (TZ 4.3)."""

import uuid

import httpx
import pytest

from app.http import UpstreamUnavailable
from tests.conftest import TOKEN


async def test_get_booking(svc, booking):
    bid = booking.create(seat_id=15)
    data = await svc.booking.get_booking(bid)
    assert data["id"] == str(bid) and data["seat_id"] == 15 and data["status"] == "held"
    assert data["expires_at"].endswith("Z")
    assert await svc.booking.get_booking(uuid.uuid4()) is None


async def test_get_booking_applies_expiry(svc, booking):
    bid = booking.create()
    booking.expire(bid)
    assert (await svc.booking.get_booking(bid))["status"] == "expired"


async def test_confirm_table(svc, booking):
    p1, p2 = uuid.uuid4(), uuid.uuid4()
    bid = booking.create(seat_id=3)
    assert await svc.booking.confirm(bid, p1) == "paid"
    assert booking.seats[3] == "sold"
    assert await svc.booking.confirm(bid, p1) == "paid"  # idempotent
    assert await svc.booking.confirm(bid, p2) == "refund_required"  # other payment
    expired = booking.create(seat_id=4)
    booking.expire(expired)
    assert await svc.booking.confirm(expired, p1) == "refund_required"
    assert booking.get(expired).status == "expired" and booking.seats[4] == "free"
    assert await svc.booking.confirm(uuid.uuid4(), p1) == "not_found"


async def test_mark_refunded(svc, booking):
    bid = booking.create()
    booking.expire(bid)
    assert await svc.booking.mark_refunded(bid, uuid.uuid4()) == "ok"
    assert booking.get(bid).status == "refunded"
    paid = booking.create(seat_id=9)
    await svc.booking.confirm(paid, uuid.uuid4())
    await svc.booking.mark_refunded(paid, uuid.uuid4())
    assert booking.get(paid).status == "paid"  # paid booking is not touched
    assert await svc.booking.mark_refunded(uuid.uuid4(), uuid.uuid4()) == "not_found"


async def test_down_raises_unavailable(svc, booking):
    booking.down = True
    with pytest.raises(UpstreamUnavailable):
        await svc.booking.get_booking(uuid.uuid4())


async def test_mock_requires_token(booking):
    bid = booking.create()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=booking.app), base_url="http://b") as c:
        assert (await c.get(f"/internal/bookings/{bid}")).status_code == 401
        assert (await c.get(f"/internal/bookings/{bid}", headers={"X-Team-Token": "x"})).status_code == 401
        assert (await c.get(f"/internal/bookings/{bid}", headers={"X-Team-Token": TOKEN})).status_code == 200
        assert (await c.get("/internal/bookings/not-a-uuid", headers={"X-Team-Token": TOKEN})).status_code == 404


async def test_booking_calls_are_logged_in_one_row(svc, booking):
    from tests.helpers import outgoing

    bid = booking.create()
    await svc.booking.get_booking(bid)
    booking.down = True
    with pytest.raises(UpstreamUnavailable):
        await svc.booking.get_booking(bid)
    rows = sorted((r for r in await outgoing(svc) if r.target == "booking"), key=lambda r: r.started_at)
    assert len(rows) == 2
    assert rows[0].response_status == 200 and rows[0].finished_at is not None and rows[0].started_at.tzinfo
    assert rows[1].response_status is None and "ConnectError" in rows[1].error
