"""One synthetic screening. Only the payment gateway is simulated."""

import asyncio
import logging
from dataclasses import dataclass, replace
from secrets import SystemRandom
from time import monotonic

import asyncpg

from app.application.errors import SeatBusy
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


async def _prepare(pool: asyncpg.Pool) -> None:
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
            """TRUNCATE booking_race.bookings, booking_race.seats, booking_race.issued_codes"""
        )
        await conn.execute("INSERT INTO booking_race.seats (id) VALUES ($1)", _SEAT)


async def _compete(pool: asyncpg.Pool, service: BookingService) -> RaceResult:
    start = asyncio.Barrier(_BUYERS)

    async def buy(buyer: int) -> int | None:
        await start.wait()
        try:
            booking = await service.reserve(_SEAT, checkout=True)
        except SeatBusy:
            return None
        code = await service.verify_code(booking.id, booking.payment_code or "")
        if code != CodeCheck.VERIFIED:
            raise RuntimeError("Checkout code rejected")
        outcome = await service.confirm(booking.id, f"race-{buyer}")
        if outcome != Confirmation.PAID:
            raise RuntimeError("Sale not confirmed")
        return buyer

    buyers = list(range(1, _BUYERS + 1))
    SystemRandom().shuffle(buyers)
    began = monotonic()
    results = await asyncio.gather(*(buy(buyer) for buyer in buyers), return_exceptions=True)
    errors = [result for result in results if isinstance(result, BaseException)]
    if errors:
        log.error("Race failed for %d participants", len(errors), exc_info=errors[0])
    winners = [result for result in results if isinstance(result, int)]
    # Count committed reservations and sales independently of the coroutine results.
    counts = await pool.fetchrow(
        """SELECT count(*) AS reserved, count(*) FILTER (WHERE status='paid') AS paid
           FROM booking_race.bookings"""
    )
    assert counts is not None
    return RaceResult(
        attempts=len(results),
        reserved=counts["reserved"],
        paid=counts["paid"],
        conflicts=results.count(None),
        errors=len(errors),
        duration_ms=round((monotonic() - began) * 1000),
        winner=winners[0] if len(winners) == 1 else None,
        seat_id=_SEAT,
    )


async def run_race(pool: asyncpg.Pool, service: BookingService) -> RaceResult:
    # Transaction-level lock covers all Uvicorn workers and auto-releases on disconnect.
    async with asyncio.timeout(10), pool.acquire() as guard, guard.transaction():
        if not await guard.fetchval("SELECT pg_try_advisory_xact_lock($1)", _RACE_LOCK):
            raise RaceBusy
        await _prepare(pool)
        sandbox = replace(service, transaction=PostgresTransactions(pool))
        return await _compete(pool, sandbox)
