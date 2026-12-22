import asyncio
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from app.config import Settings
from app.infrastructure.postgres import initialize
from app.main import create_app

pytestmark = pytest.mark.postgres
TOKEN = {"X-Team-Token": "local-test-token"}
RESET = {"seats": 3, "hold_seconds": 300}


@dataclass
class Payments:
    status: int = 200
    calls: list[httpx.Request] = field(default_factory=list)

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.status == 0:
            raise httpx.ReadTimeout("Timeout", request=request)
        return httpx.Response(self.status)


@dataclass
class Hall:
    client: httpx.AsyncClient
    pool: asyncpg.Pool
    payments: Payments

    async def reserve(self, seat_id: int = 1) -> dict:
        response = await self.client.post("/bookings", json={"seat_id": seat_id})
        assert response.status_code == 201, response.text
        return response.json()

    async def status(self, booking_id: str) -> str:
        response = await self.client.get(f"/bookings/{booking_id}")
        assert response.status_code == 200
        return response.json()["status"]

    async def seat(self, seat_id: int = 1) -> str:
        response = await self.client.get("/seats")
        assert response.status_code == 200
        return response.json()[seat_id - 1]["status"]

    async def confirm(self, booking_id: str, payment_id: str) -> str:
        response = await self.client.post(
            f"/internal/bookings/{booking_id}/confirm",
            headers=TOKEN,
            json={"payment_id": payment_id},
        )
        assert response.status_code == 200, response.text
        return response.json()["result"]

    async def refund(self, booking_id: str, payment_id: str) -> None:
        response = await self.client.post(
            f"/internal/bookings/{booking_id}/mark-refunded",
            headers=TOKEN,
            json={"payment_id": payment_id},
        )
        assert response.status_code == 200

    async def expire_hold(self, booking_id: str) -> None:
        await self.pool.execute(
            "UPDATE bookings SET expires_at=now()-interval '1s' WHERE id=$1", UUID(booking_id)
        )

    async def end_ticket(self, booking_id: str) -> None:
        await self.pool.execute(
            """UPDATE bookings SET paid_at=now()-interval '3h 1s',
               valid_until=now()-interval '1s' WHERE id=$1""",
            UUID(booking_id),
        )


@pytest.fixture
async def hall(request):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Use sh scripts/test.sh for PostgreSQL integration tests")
    if urlsplit(dsn).path != "/booking_test":
        pytest.fail("Refusing to reset a database other than booking_test")
    settings = Settings(
        booking_database_url=dsn,
        team_token=TOKEN["X-Team-Token"],
        payment_service_url="http://payment-service:8000",
        ticket_seconds=getattr(request, "param", 10_800),
    )
    payments = Payments()
    app = create_app(settings, payment_transport=httpx.MockTransport(payments.respond))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.post("/test/reset", json=RESET, headers=TOKEN)
        assert response.status_code == 200, response.text
        yield Hall(client, app.state.pool, payments)


async def test_contract_and_authentication(hall):
    client = hall.client
    assert (await client.get("/health")).status_code == 200
    assert (await client.get("/seats")).json() == [{"id": i, "status": "free"} for i in range(1, 4)]
    booking = await hall.reserve()
    assert set(booking) == {"id", "seat_id", "status", "expires_at"}
    assert booking["seat_id"] == 1 and booking["status"] == "held"
    assert UUID(booking["id"]).version == 4
    assert booking["expires_at"].endswith("Z")
    assert await hall.seat() == "held"
    path = "/internal/bookings/" + booking["id"]
    assert (await client.get(path, headers=TOKEN)).json() == booking
    assert (await client.get(path)).status_code == 401
    for endpoint in ("confirm", "mark-refunded"):
        response = await client.post(path + "/" + endpoint, json={"payment_id": "p"})
        assert response.status_code == 401
    for headers in ({}, {"X-Team-Token": "wrong"}):
        response = await client.post("/test/reset", json=RESET, headers=headers)
        assert response.status_code == 401
    assert len(hall.payments.calls) == 1
    call = hall.payments.calls[0]
    assert call.method == "POST" and call.url == "http://payment-service:8000/internal/reset"
    assert call.headers["X-Team-Token"] == TOKEN["X-Team-Token"]


async def test_not_found_and_invalid_data(hall):
    client = hall.client
    for booking_id in ("bad-uuid", str(uuid4())):
        path = f"/bookings/{booking_id}"
        assert (await client.get(path)).status_code == 404
        assert (await client.get("/internal" + path, headers=TOKEN)).status_code == 404
        for endpoint in ("confirm", "mark-refunded"):
            response = await client.post(
                f"/internal{path}/{endpoint}", json={"payment_id": "p"}, headers=TOKEN
            )
            assert response.status_code == 404
    for seat_id in (-1, 0, 4, 2**40):
        assert (await client.post("/bookings", json={"seat_id": seat_id})).status_code == 404
    assert (await client.post("/bookings", json={"seat_id": True})).status_code == 422
    invalid = await client.post("/test/reset", json={**RESET, "hold_seconds": 0}, headers=TOKEN)
    assert invalid.status_code == 422
    booking = await hall.reserve()
    for invalid_id in ("", "   ", "bad\x00id"):
        response = await client.post(
            f"/internal/bookings/{booking['id']}/confirm",
            headers=TOKEN,
            json={"payment_id": invalid_id},
        )
        assert response.status_code == 422


async def test_reset_replaces_settings_and_does_not_reuse_ids(hall):
    old = await hall.reserve()
    response = await hall.client.post(
        "/test/reset", json={"seats": 1, "hold_seconds": 10}, headers=TOKEN
    )
    assert response.status_code == 200
    assert (await hall.client.get("/seats")).json() == [{"id": 1, "status": "free"}]
    assert (await hall.client.get("/bookings/" + old["id"])).status_code == 404
    new = await hall.reserve()
    assert new["id"] != old["id"]
    created_at = await hall.pool.fetchval("SELECT created_at FROM bookings")
    assert datetime.fromisoformat(new["expires_at"]) - created_at == timedelta(seconds=10)
    await initialize(hall.pool, 999)
    assert await hall.pool.fetchval("SELECT hold_seconds FROM settings") == 10
    assert await hall.seat() == "held"
    assert len((await hall.client.get("/seats")).json()) == 1


@pytest.mark.parametrize("failure", [0, 503])
async def test_failed_payment_reset_leaves_committed_hall_and_can_be_retried(hall, failure):
    old = await hall.reserve()
    hall.payments.status = failure
    response = await hall.client.post(
        "/test/reset", json={"seats": 7, "hold_seconds": 1}, headers=TOKEN
    )
    assert response.status_code == 409
    assert (await hall.client.get("/bookings/" + old["id"])).status_code == 404
    assert await hall.pool.fetchval("SELECT hold_seconds FROM settings") == 1
    assert len((await hall.client.get("/seats")).json()) == 7
    hall.payments.status = 200
    retry = await hall.client.post("/test/reset", json=RESET, headers=TOKEN)
    assert retry.status_code == 200
    assert len((await hall.client.get("/seats")).json()) == 3


async def test_concurrent_buyers_and_unique_index(hall):
    async def buy():
        return (await hall.client.post("/bookings", json={"seat_id": 1})).status_code

    codes = await asyncio.gather(*(buy() for _ in range(100)))
    assert Counter(codes) == {201: 1, 409: 99}
    with pytest.raises(asyncpg.UniqueViolationError):
        await hall.pool.execute(
            """INSERT INTO bookings(id, seat_id, status, is_active, created_at, expires_at)
               VALUES($1, 1, 'held', true, now(), now()+interval '5min')""",
            uuid4(),
        )


async def test_concurrent_confirmation_counts_just_one_payment(hall):
    booking_id = (await hall.reserve())["id"]
    results = await asyncio.gather(*(hall.confirm(booking_id, f"p{i}") for i in range(20)))
    assert Counter(results) == {"paid": 1, "refund_required": 19}
    winner = f"p{results.index('paid')}"
    record = await hall.pool.fetchrow("SELECT * FROM bookings")
    assert record["paid_payment_id"] == winner
    assert record["valid_until"] - record["paid_at"] == timedelta(hours=3)
    assert await hall.confirm(booking_id, winner) == "paid"
    assert await hall.confirm(booking_id, "extra") == "refund_required"
    await hall.refund(booking_id, "extra")
    assert await hall.status(booking_id) == "paid"
    assert await hall.seat() == "sold"
    assert await hall.pool.fetchrow("SELECT * FROM bookings") == record
    assert (await hall.client.post("/bookings", json={"seat_id": 1})).status_code == 409


@pytest.mark.parametrize("trigger", ["seats", "booking", "reserve", "confirm"])
async def test_late_payment_cannot_release_new_hold(hall, trigger):
    old = (await hall.reserve())["id"]
    await hall.expire_hold(old)
    if trigger == "seats":
        assert await hall.seat() == "free"
    elif trigger == "booking":
        assert await hall.status(old) == "expired"
    elif trigger == "confirm":
        assert await hall.confirm(old, "late") == "refund_required"
    new = await hall.reserve()
    assert await hall.status(old) == "expired"
    assert await hall.confirm(old, "late") == "refund_required"
    await hall.refund(old, "late")
    await hall.refund(old, "late")
    assert await hall.confirm(old, "late") == "refund_required"
    assert await hall.status(old) == "refunded"
    assert await hall.status(new["id"]) == "held"
    assert await hall.seat() == "held"


@pytest.mark.parametrize("trigger", ["seats", "reserve"])
async def test_ticket_ends_and_seat_can_be_sold_again(hall, trigger):
    old = (await hall.reserve())["id"]
    await hall.confirm(old, "first")
    await hall.end_ticket(old)
    if trigger == "seats":
        assert await hall.seat() == "free"
    new = await hall.reserve()
    assert await hall.status(old) == "paid"
    assert await hall.confirm(new["id"], "second") == "paid"
    assert await hall.confirm(old, "first") == "paid"
    assert await hall.confirm(old, "extra") == "refund_required"
    await hall.refund(old, "extra")
    assert await hall.seat() == "sold"
    assert await hall.pool.fetchval("SELECT count(*) FROM bookings WHERE is_active") == 1


@pytest.mark.parametrize("hall", [0], indirect=True)
async def test_ticket_with_no_deadline(hall):
    booking_id = (await hall.reserve())["id"]
    await hall.confirm(booking_id, "forever")
    assert await hall.pool.fetchval("SELECT valid_until IS NULL FROM bookings")
    await hall.expire_hold(booking_id)
    assert await hall.status(booking_id) == "paid"
    assert await hall.seat() == "sold"


@pytest.mark.parametrize("hall", [1], indirect=True)
async def test_real_clock_and_background_expiry_without_api_reads(hall):
    response = await hall.client.post(
        "/test/reset", headers=TOKEN, json={"seats": 2, "hold_seconds": 1}
    )
    assert response.status_code == 200
    await hall.reserve(1)
    paid = await hall.reserve(2)
    assert await hall.confirm(paid["id"], "short") == "paid"
    async with asyncio.timeout(5):
        sql = "SELECT count(*) FROM bookings WHERE is_active"
        for _ in range(50):
            if not await hall.pool.fetchval(sql):
                break
            await asyncio.sleep(0.1)
    states = await hall.pool.fetch("SELECT status FROM bookings ORDER BY seat_id")
    assert [row["status"] for row in states] == ["expired", "paid"]
    free = await hall.pool.fetch(
        "SELECT count(*) AS n FROM seats WHERE status='free' GROUP BY film_id"
    )
    assert [row["n"] for row in free] == [2, 2, 2, 2]


async def test_confirmation_cannot_use_stale_time_after_lock_wait(hall):
    booking = await hall.reserve()
    async with hall.pool.acquire() as conn:
        await conn.execute("UPDATE bookings SET expires_at=clock_timestamp()+interval '0.4s'")
        async with conn.transaction():
            await conn.execute("SELECT id FROM seats WHERE id=1 FOR UPDATE")
            pending = asyncio.create_task(hall.confirm(booking["id"], "waiting"))
            await asyncio.sleep(0.55)
            assert not pending.done()
    assert await pending == "refund_required"
    assert await hall.seat() == "free"


async def test_internal_booking_list(hall):
    client = hall.client
    assert (await client.get("/internal/bookings")).status_code == 401
    first = await hall.reserve(1)
    second = await hall.reserve(2)
    await hall.expire_hold(first["id"])
    response = await client.get("/internal/bookings", headers=TOKEN)
    assert response.status_code == 200
    items = response.json()
    assert [item["id"] for item in items] == [second["id"], first["id"]]
    assert [item["status"] for item in items] == ["held", "expired"]
    assert set(items[0]) == {
        "id",
        "seat_id",
        "status",
        "expires_at",
        "created_at",
        "paid_payment_id",
        "paid_at",
        "valid_until",
        "refund_payment_id",
        "cancelled_at",
    }
    limited = await client.get("/internal/bookings?limit=1", headers=TOKEN)
    assert len(limited.json()) == 1
    assert (await client.get("/internal/bookings?limit=0", headers=TOKEN)).status_code == 422


async def test_cancel_held_and_paid(hall):
    client = hall.client
    path = "/internal/bookings/{}/cancel"
    held = await hall.reserve(1)
    assert (await client.post(path.format(held["id"]), json={})).status_code == 401
    r = await client.post(path.format(held["id"]), json={"window_seconds": 1200}, headers=TOKEN)
    assert r.status_code == 200
    assert r.json() == {"result": "cancelled", "status": "cancelled", "payment_id": None}
    assert await hall.seat(1) == "free" and await hall.status(held["id"]) == "cancelled"
    assert await hall.confirm(held["id"], "late") == "refund_required"
    again = await hall.reserve(1)  # the seat can be sold again

    paid = await hall.reserve(2)
    assert await hall.confirm(paid["id"], "pay-2") == "paid"
    await hall.pool.execute(
        "UPDATE bookings SET paid_at = now() - interval '21 minutes' WHERE id = $1",
        UUID(paid["id"]),
    )
    late = await client.post(path.format(paid["id"]), json={"window_seconds": 1200}, headers=TOKEN)
    assert late.status_code == 409 and late.json()["reason"] == "too_late"
    assert await hall.seat(2) == "sold"
    r = await client.post(path.format(paid["id"]), json={"window_seconds": None}, headers=TOKEN)
    assert r.json() == {"result": "cancelled", "status": "cancelled", "payment_id": "pay-2"}
    assert await hall.seat(2) == "free"
    details = await client.get(f"/internal/bookings/{paid['id']}/details", headers=TOKEN)
    assert details.json()["refund_payment_id"] == "pay-2" and details.json()["paid_at"]
    await hall.refund(paid["id"], "pay-2")
    assert await hall.status(paid["id"]) == "refunded"
    repeat = await client.post(path.format(paid["id"]), json={}, headers=TOKEN)
    assert repeat.json()["payment_id"] == "pay-2"

    await hall.expire_hold(again["id"])
    gone = await client.post(path.format(again["id"]), json={}, headers=TOKEN)
    assert gone.status_code == 409 and gone.json()["reason"] == "not_cancellable"
    missing = await client.post(path.format(uuid4()), json={}, headers=TOKEN)
    assert missing.status_code == 404


async def test_competing_reservations_are_independent_per_film(hall):
    async def reserve(film_id):
        return await hall.client.post("/bookings", json={"seat_id": 2, "film_id": film_id})

    films = [1, 2, 3, 4] * 5
    responses = await asyncio.gather(*(reserve(film_id) for film_id in films))
    winners = {}
    for film_id, response in zip(films, responses, strict=True):
        if response.status_code == 409:
            continue
        assert response.status_code == 201
        assert film_id not in winners
        booking = response.json()
        assert booking.get("film_id", 1) == film_id
        assert booking["seat_id"] == 2
        winners[film_id] = booking["id"]
    assert len(set(winners.values())) == 4
    assert await hall.confirm(winners[2], "film-2") == "paid"
    response = await hall.client.post(
        f"/internal/bookings/{winners[3]}/cancel", json={}, headers=TOKEN
    )
    assert response.json()["result"] == "cancelled"
    await hall.expire_hold(winners[4])
    for film_id, expected in enumerate(["held", "sold", "free", "free"], start=1):
        response = await hall.client.get("/seats", params={"film_id": film_id})
        places = response.json()
        assert len(places) == 3
        assert places[1] == {"id": 2, "status": expected}
    assert await hall.seat(2) == "held"
    assert (await reserve(2)).status_code == 409
    assert (await reserve(3)).status_code == 201
    assert (await reserve(4)).status_code == 201


async def test_invalid_film_never_falls_back_to_first_film(hall):
    for value in [0, 5, -1, "oops", None, True]:
        response = await hall.client.post("/bookings", json={"film_id": value, "seat_id": 1})
        assert response.status_code == 422
    for value in ["0", "5", "not-a-film"]:
        assert (await hall.client.get("/seats", params={"film_id": value})).status_code == 422
    assert await hall.seat(1) == "free"
