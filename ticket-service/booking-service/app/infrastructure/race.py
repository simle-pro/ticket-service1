"""Concurrent checkout in a private screening with simulated network and cards."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from secrets import SystemRandom
from time import monotonic

import asyncpg

from app.application.errors import SeatBusy
from app.application.ports import BookingRepository
from app.application.service import BookingService
from app.domain.models import CodeCheck, Confirmation
from app.infrastructure.postgres import PostgresTransactions

_BUYERS = 300
_SEAT = 1
_RACE_LOCK = 71002
log = logging.getLogger(__name__)


class RaceBusy(Exception):
    pass


@dataclass(frozen=True, slots=True)
class RaceResult:
    attempts: int
    reserved: int
    paid: int
    conflicts: int
    errors: int
    duration_ms: int
    winner: int | None
    seat_id: int
    seat_sold: bool
    debits: int
    first_arrival: int
    # One-way simulated delay, indexed by buyer number minus one.
    delays_ms: list[int]


async def _prepare(pool: asyncpg.Pool, delays: list[int]) -> None:
    # Commit the throttle before starting. It also applies if the run times out.
    async with pool.acquire() as conn, conn.transaction():
        allowed = await conn.fetchval(
            """UPDATE booking_race.settings SET last_race_at = clock_timestamp()
               WHERE last_race_at IS NULL OR last_race_at < clock_timestamp() - interval '10s'
               RETURNING id"""
        )
        if not allowed:
            raise RaceBusy
        await conn.execute(
            """TRUNCATE booking_race.buyers, booking_race.bookings,
                        booking_race.seats, booking_race.issued_codes"""
        )
        await conn.execute("INSERT INTO booking_race.seats (id) VALUES ($1)", _SEAT)
        await conn.execute(
            """INSERT INTO booking_race.buyers (id, delay_ms)
               SELECT buyer, delay FROM unnest($1::integer[]) WITH ORDINALITY AS t(delay, buyer)""",
            delays,
        )


async def _compete(pool: asyncpg.Pool, service: BookingService, delays: list[int]) -> RaceResult:
    start = asyncio.Barrier(_BUYERS + 1)
    delivered = [asyncio.Event() for _ in delays]
    arrivals: list[int] = []
    first_locked = asyncio.Event()

    @asynccontextmanager
    async def first_transaction(*, exclusive: bool = False) -> AsyncIterator[BookingRepository]:
        # A slower connection checkout must not let a later request jump the queue.
        # Release the other arrivals as soon as PostgreSQL locks the row, before
        # the first buyer has inserted a hold, committed or attempted payment.
        async with service.transaction(exclusive=exclusive) as repo:
            await repo.lock_seat(_SEAT, 1)
            first_locked.set()
            yield repo

    async def buy(buyer: int, packet: asyncio.Event) -> int | None:
        await start.wait()
        await packet.wait()
        arrivals.append(buyer)
        try:
            if len(arrivals) == 1:
                first = replace(service, transaction=first_transaction)
                try:
                    booking = await first.reserve(_SEAT, checkout=True)
                finally:
                    # Unblock contenders even if the first connection failed.
                    first_locked.set()
            else:
                await first_locked.wait()
                booking = await service.reserve(_SEAT, checkout=True)
        except SeatBusy:
            return None
        code = await service.verify_code(booking.id, booking.payment_code or "")
        if code != CodeCheck.VERIFIED:
            raise RuntimeError("Checkout code rejected")
        outcome = await service.confirm(booking.id, f"race-{buyer}")
        if outcome != Confirmation.PAID:
            raise RuntimeError("Sale not confirmed")
        # Only a committed, matching sale can spend this buyer's test balance once.
        charged = await pool.fetchval(
            """UPDATE booking_race.buyers AS u SET balance = balance - 100, booking_id = b.id
               FROM booking_race.bookings AS b
               WHERE u.id = $1 AND u.booking_id IS NULL AND u.balance >= 100
                 AND b.id = $2 AND b.status = 'paid' AND b.paid_payment_id = 'race-' || u.id
               RETURNING u.id""",
            buyer,
            booking.id,
        )
        if charged != buyer:
            raise RuntimeError("Test card charge failed")
        return buyer

    # A single send time for all tasks. Network delivery is distinct from the
    # real reservation, verification and payment operations. Never skip losers.
    began = monotonic()
    requests = asyncio.gather(
        *(buy(i, packet) for i, packet in enumerate(delivered, 1)), return_exceptions=True
    )
    try:
        await start.wait()
        loop = asyncio.get_running_loop()
        sent = loop.time()
        for packet, delay in zip(delivered, delays, strict=True):
            loop.call_at(sent + delay / 1000, packet.set)
        results = await requests
    finally:
        if not requests.done():
            requests.cancel()
            await asyncio.gather(requests, return_exceptions=True)
    errors = [result for result in results if isinstance(result, BaseException)]
    if errors:
        log.error("Race failed for %d participants", len(errors), exc_info=errors[0])
    winners = [result for result in results if isinstance(result, int)]
    # Verify against committed rows independently of the coroutine results.
    counts = await pool.fetchrow(
        """SELECT count(*) AS reserved, count(*) FILTER (WHERE status='paid') AS paid,
                  (SELECT status='sold' FROM booking_race.seats WHERE id=$1) AS seat_sold,
                  (SELECT count(*) FROM booking_race.buyers WHERE balance=400) AS debits,
                  (SELECT min(id) FROM booking_race.buyers WHERE booking_id IS NOT NULL) AS buyer
           FROM booking_race.bookings""",
        _SEAT,
    )
    assert counts is not None
    return RaceResult(
        attempts=len(results),
        reserved=counts["reserved"],
        paid=counts["paid"],
        conflicts=results.count(None),
        errors=len(errors),
        duration_ms=round((monotonic() - began) * 1000),
        winner=counts["buyer"] if winners == [counts["buyer"]] else None,
        seat_id=_SEAT,
        seat_sold=counts["seat_sold"],
        debits=counts["debits"],
        first_arrival=arrivals[0],
        delays_ms=delays,
    )


async def run_race(pool: asyncpg.Pool, service: BookingService) -> RaceResult:
    # Transaction-level lock covers all Uvicorn workers and auto-releases on disconnect.
    async with asyncio.timeout(10), pool.acquire() as guard, guard.transaction():
        if not await guard.fetchval("SELECT pg_try_advisory_xact_lock($1)", _RACE_LOCK):
            raise RaceBusy
        delays = SystemRandom().sample(range(10, 551), _BUYERS)
        await _prepare(pool, delays)
        sandbox = replace(service, transaction=PostgresTransactions(pool))
        return await _compete(pool, sandbox, delays)
