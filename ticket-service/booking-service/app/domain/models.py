from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4


class SeatStatus(StrEnum):
    FREE = "free"
    HELD = "held"
    SOLD = "sold"


class BookingStatus(StrEnum):
    HELD = "held"
    PAID = "paid"
    EXPIRED = "expired"
    REFUNDED = "refunded"


class Confirmation(StrEnum):
    PAID = "paid"
    REFUND_REQUIRED = "refund_required"


@dataclass(frozen=True, slots=True)
class Seat:
    id: int
    status: SeatStatus


@dataclass(frozen=True, slots=True)
class Booking:
    id: UUID
    seat_id: int
    status: BookingStatus
    expires_at: datetime
    created_at: datetime
    is_active: bool
    paid_payment_id: str | None = None
    paid_at: datetime | None = None
    valid_until: datetime | None = None

    @classmethod
    def hold(cls, seat_id: int, now: datetime, seconds: int) -> "Booking":
        return cls(
            id=uuid4(),
            seat_id=seat_id,
            status=BookingStatus.HELD,
            created_at=now,
            expires_at=now + timedelta(seconds=seconds),
            is_active=True,
        )

    def expire(self, now: datetime) -> "Booking":
        if not self.is_active:
            return self
        if self.status == BookingStatus.HELD and self.expires_at <= now:
            return replace(self, status=BookingStatus.EXPIRED, is_active=False)
        if self.valid_until is not None and self.valid_until <= now:
            return replace(self, is_active=False)
        return self

    def confirm(
        self, payment_id: str, now: datetime, ticket_seconds: int
    ) -> tuple["Booking", Confirmation]:
        current = self.expire(now)
        if current.status == BookingStatus.PAID and current.paid_payment_id == payment_id:
            return current, Confirmation.PAID
        if current.status != BookingStatus.HELD:
            return current, Confirmation.REFUND_REQUIRED
        paid = replace(
            current,
            status=BookingStatus.PAID,
            paid_payment_id=payment_id,
            paid_at=now,
            valid_until=now + timedelta(seconds=ticket_seconds) if ticket_seconds else None,
        )
        return paid, Confirmation.PAID

    def mark_refunded(self) -> "Booking":
        if self.status == BookingStatus.PAID:
            return self
        return replace(self, status=BookingStatus.REFUNDED, is_active=False)
