from dataclasses import dataclass
from uuid import UUID

from app.application.errors import NotFound, SeatBusy
from app.application.ports import BookingRepository, PaymentGateway, Transactions
from app.domain.models import Booking, CancelOutcome, Confirmation, Seat, SeatStatus


async def _locked_booking(repo: BookingRepository, booking_id: UUID) -> Booking:
    booking = await repo.lock_booking(booking_id)
    if booking is None:
        raise NotFound("Booking not found")
    return booking


async def _apply_change(repo: BookingRepository, before: Booking, after: Booking) -> None:
    if after == before:
        return
    await repo.update(after)
    if before.is_active and not after.is_active:
        await repo.set_seat_status(after.seat_id, after.film_id, SeatStatus.FREE)
    elif after.is_active and after.paid_at is not None:
        await repo.set_seat_status(after.seat_id, after.film_id, SeatStatus.SOLD)


@dataclass(frozen=True, slots=True)
class BookingService:
    transaction: Transactions
    payments: PaymentGateway
    ticket_seconds: int

    async def seats(self, film_id: int = 1) -> list[Seat]:
        async with self.transaction() as repo:
            await repo.release_due()
            return await repo.list_seats(film_id)

    async def reserve(self, seat_id: int, film_id: int = 1) -> Booking:
        async with self.transaction() as repo:
            seat = await repo.lock_seat(seat_id, film_id)
            if seat is None:
                raise NotFound("Seat not found")
            if seat.status != SeatStatus.FREE:
                previous = await repo.lock_active(seat_id, film_id)
                if previous is None:
                    raise SeatBusy
                released = previous.expire(await repo.now())
                if released.is_active:
                    raise SeatBusy
                await _apply_change(repo, previous, released)

            seconds = await repo.hold_seconds()
            booking = Booking.hold(seat_id, await repo.now(), seconds, film_id)
            await repo.add(booking)
            await repo.set_seat_status(seat_id, film_id, SeatStatus.HELD)
            return booking

    async def get(self, booking_id: UUID) -> Booking:
        async with self.transaction() as repo:
            booking = await _locked_booking(repo, booking_id)
            current = booking.expire(await repo.now())
            await _apply_change(repo, booking, current)
            return current

    async def confirm(self, booking_id: UUID, payment_id: str) -> Confirmation:
        async with self.transaction() as repo:
            booking = await _locked_booking(repo, booking_id)
            updated, result = booking.confirm(payment_id, await repo.now(), self.ticket_seconds)
            await _apply_change(repo, booking, updated)
            return result

    async def mark_refunded(self, booking_id: UUID) -> None:
        async with self.transaction() as repo:
            booking = await _locked_booking(repo, booking_id)
            current = booking.expire(await repo.now()).mark_refunded()
            await _apply_change(repo, booking, current)

    async def cancel(
        self, booking_id: UUID, window_seconds: int | None
    ) -> tuple[Booking, CancelOutcome]:
        async with self.transaction() as repo:
            booking = await _locked_booking(repo, booking_id)
            updated, outcome = booking.cancel(await repo.now(), window_seconds)
            await _apply_change(repo, booking, updated)
            return updated, outcome

    async def recent(self, limit: int) -> list[Booking]:
        # Read-only view for the admin page: expiry is applied to the answer, not written.
        async with self.transaction() as repo:
            now = await repo.now()
            return [booking.expire(now) for booking in await repo.list_bookings(limit)]

    async def reset(self, seats: int, hold_seconds: int) -> None:
        async with self.transaction(exclusive=True) as repo:
            await repo.reset(seats, hold_seconds)
        await self.payments.reset()

    async def release_due(self) -> None:
        async with self.transaction() as repo:
            await repo.release_due()
