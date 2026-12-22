from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID

import asyncpg

from app.application.errors import SeatBusy
from app.application.ports import BookingRepository
from app.domain.models import Booking, BookingStatus, Seat, SeatStatus

_SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
_RESET_LOCK_KEY = 71001
_INSERT_SEATS = """
INSERT INTO seats (film_id, id)
SELECT film, seat FROM generate_series(1, 4) AS film
CROSS JOIN generate_series(1, $1::integer) AS seat
"""

_DUE = """b.is_active AND (
    (b.status = 'held' AND b.expires_at <= statement_timestamp()) OR
    (b.status = 'paid' AND b.valid_until <= statement_timestamp())
)"""
_RELEASE_DUE = f"""
WITH locked_seats AS MATERIALIZED (
    SELECT s.film_id, s.id FROM seats s
    JOIN bookings b ON b.seat_id = s.id AND b.film_id = s.film_id
    WHERE {_DUE}
    ORDER BY s.film_id, s.id FOR UPDATE OF s
), due AS MATERIALIZED (
    SELECT b.id FROM locked_seats s
    JOIN bookings b ON b.seat_id = s.id AND b.film_id = s.film_id
    WHERE {_DUE}
    FOR UPDATE OF b
), released AS (
    UPDATE bookings AS b
    SET is_active = false,
        status = CASE WHEN b.status = 'held' THEN 'expired' ELSE b.status END
    FROM due
    WHERE b.id = due.id
    RETURNING b.film_id, b.seat_id
)
UPDATE seats AS s SET status = 'free'
FROM released WHERE s.id = released.seat_id AND s.film_id = released.film_id
"""


async def initialize(pool: asyncpg.Pool, hold_seconds: int) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", _RESET_LOCK_KEY)
        await conn.execute(_SCHEMA)
        created = await conn.fetchval(
            """INSERT INTO settings (hold_seconds) VALUES ($1)
               ON CONFLICT (id) DO NOTHING RETURNING id""",
            hold_seconds,
        )
        if created:
            await conn.execute(_INSERT_SEATS, 100)


def _booking(row: asyncpg.Record | None) -> Booking | None:
    if row is None:
        return None
    return Booking(
        id=row["id"],
        seat_id=row["seat_id"],
        film_id=row["film_id"],
        status=BookingStatus(row["status"]),
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        is_active=row["is_active"],
        paid_payment_id=row["paid_payment_id"],
        paid_at=row["paid_at"],
        valid_until=row["valid_until"],
        refund_payment_id=row["refund_payment_id"],
        cancelled_at=row["cancelled_at"],
    )


class PostgresRepository:
    def __init__(self, connection: asyncpg.pool.PoolConnectionProxy) -> None:
        self.db = connection

    async def now(self) -> datetime:
        value: datetime = await self.db.fetchval("SELECT clock_timestamp()")
        return value

    async def hold_seconds(self) -> int:
        seconds: int = await self.db.fetchval("SELECT hold_seconds FROM settings WHERE id")
        return seconds

    async def list_seats(self, film_id: int) -> list[Seat]:
        rows = await self.db.fetch(
            f"""SELECT s.id, CASE WHEN {_DUE} THEN 'free' ELSE s.status END AS status
                FROM seats s
                LEFT JOIN bookings b
                  ON b.seat_id = s.id AND b.film_id = s.film_id AND b.is_active
                WHERE s.film_id = $1
                ORDER BY s.id""",
            film_id,
        )
        return [Seat(row["id"], SeatStatus(row["status"])) for row in rows]

    async def lock_seat(self, seat_id: int, film_id: int) -> Seat | None:
        row = await self.db.fetchrow(
            "SELECT id, status FROM seats WHERE id = $1 AND film_id = $2 FOR UPDATE",
            seat_id,
            film_id,
        )
        return Seat(row["id"], SeatStatus(row["status"])) if row else None

    async def lock_active(self, seat_id: int, film_id: int) -> Booking | None:
        return _booking(
            await self.db.fetchrow(
                """SELECT * FROM bookings
                   WHERE seat_id = $1 AND film_id = $2 AND is_active FOR UPDATE""",
                seat_id,
                film_id,
            )
        )

    async def lock_booking(self, booking_id: UUID) -> Booking | None:
        seat_id = await self.db.fetchval(
            """SELECT s.id FROM seats s
               JOIN bookings b ON b.seat_id = s.id AND b.film_id = s.film_id
               WHERE b.id = $1 FOR UPDATE OF s""",
            booking_id,
        )
        if seat_id is None:
            return None
        return _booking(
            await self.db.fetchrow("SELECT * FROM bookings WHERE id = $1 FOR UPDATE", booking_id)
        )

    async def set_seat_status(self, seat_id: int, film_id: int, status: SeatStatus) -> None:
        await self.db.execute(
            "UPDATE seats SET status = $3 WHERE id = $1 AND film_id = $2",
            seat_id,
            film_id,
            status,
        )

    async def add(self, booking: Booking) -> None:
        await self.db.execute(
            """INSERT INTO bookings
                   (id, seat_id, status, expires_at, is_active, created_at, film_id)
               VALUES ($1, $2, $3, $4, $5, $6, $7)""",
            booking.id,
            booking.seat_id,
            booking.status,
            booking.expires_at,
            booking.is_active,
            booking.created_at,
            booking.film_id,
        )

    async def update(self, booking: Booking) -> None:
        await self.db.execute(
            """UPDATE bookings SET status = $2, is_active = $3, paid_payment_id = $4,
               paid_at = $5, valid_until = $6, refund_payment_id = $7, cancelled_at = $8
               WHERE id = $1""",
            booking.id,
            booking.status,
            booking.is_active,
            booking.paid_payment_id,
            booking.paid_at,
            booking.valid_until,
            booking.refund_payment_id,
            booking.cancelled_at,
        )

    async def release_due(self) -> None:
        await self.db.execute(_RELEASE_DUE)

    async def list_bookings(self, limit: int) -> list[Booking]:
        rows = await self.db.fetch(
            "SELECT * FROM bookings ORDER BY created_at DESC, id LIMIT $1", limit
        )
        return [booking for row in rows if (booking := _booking(row)) is not None]

    async def reset(self, seats: int, hold_seconds: int) -> None:
        await self.db.execute("TRUNCATE bookings, seats")
        await self.db.execute(_INSERT_SEATS, seats)
        await self.db.execute("UPDATE settings SET hold_seconds = $1 WHERE id", hold_seconds)


class PostgresTransactions:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    @asynccontextmanager
    async def __call__(self, *, exclusive: bool = False) -> AsyncIterator[BookingRepository]:
        gate = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
        try:
            async with self.pool.acquire(timeout=15) as conn, conn.transaction():
                await conn.execute(f"SELECT {gate}($1)", _RESET_LOCK_KEY)
                yield PostgresRepository(conn)
        except (
            asyncpg.UniqueViolationError,
            asyncpg.SerializationError,
            asyncpg.DeadlockDetectedError,
        ) as exc:
            raise SeatBusy from exc
