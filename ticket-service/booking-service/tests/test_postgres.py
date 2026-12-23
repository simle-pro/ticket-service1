import asyncio
import os
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from app.config import Settings
from app.infrastructure.postgres import PostgresTransactions, initialize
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

    codes = await asyncio.gather(*(buy() for _ in range(300)))
    assert Counter(codes) == {201: 1, 409: 299}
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


async def reserve_for_checkout(hall, seat_id=1, film_id=1):
    response = await hall.client.post(
        "/internal/bookings", json={"seat_id": seat_id, "film_id": film_id}, headers=TOKEN
    )
    assert response.status_code == 201
    return response.json()


async def test_checkout_code_contract_and_visibility(hall, monkeypatch):
    client = hall.client
    monkeypatch.setattr("app.application.service.randbelow", lambda _: 42)
    assert (await client.post("/internal/bookings", json={"seat_id": 1})).status_code == 401
    await client.post("/test/reset", headers=TOKEN, json={"seats": 3, "hold_seconds": 10})
    booking = await reserve_for_checkout(hall, film_id=3)
    bid = booking["id"]
    path = f"/internal/bookings/{bid}"
    assert booking["film_id"] == 3 and booking["payment_code"] == "0000000042"
    details = (await client.get(path + "/details", headers=TOKEN)).json()
    assert details["payment_code"] == booking["payment_code"]
    assert datetime.fromisoformat(booking["expires_at"]) - datetime.fromisoformat(
        details["created_at"]
    ) == timedelta(minutes=10)
    public = (await client.get(f"/bookings/{bid}")).json()
    assert set(public) == {"id", "seat_id", "film_id", "status", "expires_at"}
    assert (await client.get(path, headers=TOKEN)).json() == {**public, "requires_code": True}
    assert "payment_code" not in (await client.get("/internal/bookings", headers=TOKEN)).json()[0]
    assert (await client.get(path + "/details")).status_code == 401
    check = path + "/verify-code"
    data = {"code": booking["payment_code"]}
    assert (await client.post(check, json=data)).status_code == 401
    assert (await client.post(check, json=data, headers=TOKEN)).json() == {"result": "verified"}
    missing = f"/internal/bookings/{uuid4()}/verify-code"
    assert (await client.post(missing, json=data, headers=TOKEN)).status_code == 404
    legacy = await hall.reserve(2)
    legacy_check = f"/internal/bookings/{legacy['id']}/verify-code"
    assert (await client.post(legacy_check, json=data, headers=TOKEN)).status_code == 409


async def test_active_codes_are_unique_and_retry_collisions(hall, monkeypatch):
    draws = iter([12, 12, 13])
    monkeypatch.setattr("app.application.service.randbelow", lambda _: next(draws))
    first, second = await asyncio.gather(
        reserve_for_checkout(hall, film_id=1), reserve_for_checkout(hall, film_id=2)
    )
    assert {first["payment_code"], second["payment_code"]} == {"0000000012", "0000000013"}
    path = f"/internal/bookings/{first['id']}/verify-code"
    wrong = {"code": second["payment_code"]}
    assert (await hall.client.post(path, json=wrong, headers=TOKEN)).status_code == 403
    assert (
        await hall.client.post(path, json={"code": "１２３４５６７８９０"}, headers=TOKEN)
    ).status_code == 403
    assert (await hall.client.post(path, json={"code": 12}, headers=TOKEN)).status_code == 403
    with pytest.raises(asyncpg.UniqueViolationError):
        await hall.pool.execute(
            "UPDATE bookings SET payment_code=$1 WHERE id=$2",
            first["payment_code"],
            UUID(second["id"]),
        )


async def test_code_attempts_are_serialized_with_temporary_lockout(hall):
    booking = await reserve_for_checkout(hall)
    path = f"/internal/bookings/{booking['id']}/verify-code"
    correct = booking["payment_code"]
    wrong = f"{(int(correct) + 1) % 10_000_000_000:010d}"

    async def check(code):
        return (await hall.client.post(path, json={"code": code}, headers=TOKEN)).status_code

    attempts = await asyncio.gather(*(check(wrong) for _ in range(9)))
    assert Counter(attempts) == {403: 5, 429: 4}
    assert await check(correct) == 429
    await hall.pool.execute("UPDATE bookings SET code_blocked_until=now()-interval '1s'")
    assert await check(correct) == 200
    assert await hall.status(booking["id"]) == "held"


@pytest.mark.parametrize("transition", ["cancel", "confirm", "expire", "release_due", "refund"])
async def test_inactive_code_is_cleared_and_cannot_be_reused(hall, transition, monkeypatch):
    draws = iter([314159, 314159, 271828])
    monkeypatch.setattr("app.application.service.randbelow", lambda _: next(draws))
    booking = await reserve_for_checkout(hall)
    bid = booking["id"]
    path = f"/internal/bookings/{bid}"
    client = hall.client
    if transition == "cancel":
        assert (await client.post(path + "/cancel", json={}, headers=TOKEN)).status_code == 200
    elif transition == "confirm":
        assert await hall.confirm(bid, "test-charge") == "paid"
    elif transition == "refund":
        await hall.refund(bid, "test-refund")
    else:
        await hall.expire_hold(bid)
        if transition == "release_due":
            assert await hall.seat() == "free"
    data = {"code": booking["payment_code"]}
    assert (await client.post(path + "/verify-code", headers=TOKEN, json=data)).status_code == 409
    assert "payment_code" not in (await client.get(path + "/details", headers=TOKEN)).json()
    assert await hall.pool.fetchval("SELECT payment_code IS NULL FROM bookings")
    assert await hall.seat() == ("sold" if transition == "confirm" else "free")
    next_booking = await reserve_for_checkout(hall, seat_id=2)
    assert next_booking["payment_code"] == "0000271828"
    assert (await client.post(path + "/verify-code", headers=TOKEN, json=data)).status_code == 409


async def test_upgrade_legacy_six_digit_checkout(hall):
    await hall.pool.execute(
        """ALTER TABLE bookings DROP CONSTRAINT ck_booking_code_v10;
           ALTER TABLE bookings ADD CHECK (
               payment_code IS NULL OR
               (status = 'held' AND requires_code AND payment_code ~ '^[0-9]{6}$')
           )"""
    )
    await hall.pool.execute(
        """INSERT INTO bookings (id, seat_id, status, expires_at, is_active, created_at,
                                 requires_code, payment_code)
           VALUES ($1, 2, 'held', now()+interval '5 min', true, now(), true, '012345')""",
        uuid4(),
    )
    await initialize(hall.pool, 300)
    assert await hall.pool.fetchval("SELECT payment_code FROM bookings") == "0000012345"
    assert await hall.pool.fetchval("SELECT count(*) FROM issued_codes") == 1
    with pytest.raises(asyncpg.CheckViolationError):
        await hall.pool.execute("UPDATE bookings SET payment_code='123456'")


async def test_race_is_authenticated_isolated_and_rate_limited(hall):
    held = await reserve_for_checkout(hall)
    before = await hall.pool.fetch("SELECT * FROM bookings")
    calls = len(hall.payments.calls)
    assert (await hall.client.post("/internal/race")).status_code == 401
    await hall.pool.execute("UPDATE booking_race.settings SET last_race_at = NULL")
    responses = await asyncio.gather(
        *(hall.client.post("/internal/race", headers=TOKEN) for _ in range(2))
    )
    assert sorted(res.status_code for res in responses) == [200, 429]
    result = next(res.json() for res in responses if res.status_code == 200)
    delays = result.pop("delays_ms")
    assert len(delays) == len(set(delays)) == 300 and min(delays) > 0
    winner = result.pop("winner")
    assert winner == result.pop("first_arrival") == delays.index(min(delays)) + 1
    cards = await hall.pool.fetch("SELECT * FROM booking_race.buyers ORDER BY id")
    assert [card["delay_ms"] for card in cards] == delays
    assert Counter(card["balance"] for card in cards) == {400: 1, 500: 299}
    assert cards[winner - 1]["booking_id"] == await hall.pool.fetchval(
        "SELECT id FROM booking_race.bookings WHERE status='paid' AND paid_payment_id=$1",
        f"race-{winner}",
    )
    assert 0 < result.pop("duration_ms") < 10000
    assert result == {
        "attempts": 300,
        "seat_sold": True,
        "debits": 1,
        "reserved": 1,
        "paid": 1,
        "conflicts": 299,
        "errors": 0,
        "seat_id": 1,
    }
    assert (await hall.client.post("/internal/race", headers=TOKEN)).status_code == 429
    assert await hall.pool.fetch("SELECT * FROM bookings") == before
    assert await hall.status(held["id"]) == "held"
    assert await hall.seat() == "held"
    assert len(hall.payments.calls) == calls


async def test_first_arrival_survives_slow_database_connection(hall, monkeypatch):
    original = PostgresTransactions.__call__
    first = True

    @asynccontextmanager
    async def delayed(self, *, exclusive=False):
        nonlocal first
        if first:
            first = False
            # Other buyers reach the service while the first connection opens.
            await asyncio.sleep(0.12)
        async with original(self, exclusive=exclusive) as repo:
            yield repo

    monkeypatch.setattr(PostgresTransactions, "__call__", delayed)
    await hall.pool.execute("UPDATE booking_race.settings SET last_race_at = NULL")
    response = await hall.client.post("/internal/race", headers=TOKEN)
    assert response.status_code == 200
    data = response.json()
    delays = data["delays_ms"]
    assert data["winner"] == data["first_arrival"] == delays.index(min(delays)) + 1
    assert data["paid"] == data["debits"] == data["reserved"] == 1
    assert data["attempts"] == 300 and data["conflicts"] == 299 and data["errors"] == 0


async def test_change_seat_is_atomic_and_keeps_first_deadline(hall: Hall) -> None:
    async def choose(seat: int, old_id: str | None = None) -> httpx.Response:
        return await hall.client.post(
            "/internal/bookings", headers=TOKEN, json={"seat_id": seat, "replace_id": old_id}
        )

    first = (await choose(1)).json()
    occupied = (await choose(2)).json()
    assert (await choose(2, first["id"])).status_code == 409
    assert await hall.seat(1) == "held" and await hall.status(first["id"]) == "held"
    assert await hall.status(occupied["id"]) == "held"
    other = await choose(3, first["id"])
    assert other.status_code == 201
    current = other.json()
    assert current["id"] != first["id"] and current["payment_code"] != first["payment_code"]
    assert current["expires_at"] == first["expires_at"]
    assert await hall.status(first["id"]) == "cancelled" and await hall.seat(1) == "free"
    assert await hall.seat(3) == "held"
    assert await hall.confirm(first["id"], "late") == "refund_required"
    assert await hall.confirm(current["id"], "paid-elsewhere") == "paid"
    assert (await choose(1, current["id"])).status_code == 409
    path = f"/internal/bookings/{current['id']}/release"
    assert (await hall.client.post(path, headers=TOKEN)).status_code == 409
    assert await hall.seat(3) == "sold"
    path = f"/internal/bookings/{occupied['id']}/release"
    assert (await hall.client.post(path)).status_code == 401
    assert (await hall.client.post(path, headers=TOKEN)).status_code == 200
    assert await hall.seat(2) == "free"


async def test_same_hold_cannot_move_to_two_seats_or_extend_after_expiry(hall: Hall) -> None:
    first = (
        await hall.client.post("/internal/bookings", headers=TOKEN, json={"seat_id": 1})
    ).json()
    results = await asyncio.gather(
        *(
            hall.client.post(
                "/internal/bookings", headers=TOKEN, json={"seat_id": i, "replace_id": first["id"]}
            )
            for i in (2, 3)
        )
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    winner = next(r.json() for r in results if r.status_code == 201)
    assert winner["expires_at"] == first["expires_at"]
    await hall.expire_hold(winner["id"])
    retry = await hall.client.post(
        "/internal/bookings", headers=TOKEN, json={"seat_id": 1, "replace_id": winner["id"]}
    )
    assert retry.status_code == 409
    assert await hall.seat(1) == "free"
