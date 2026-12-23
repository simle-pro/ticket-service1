from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from secrets import compare_digest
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
    CANCELLED = "cancelled"


class CodeCheck(StrEnum):
    VERIFIED = "verified"
    INVALID = "invalid"
    LOCKED = "locked"
    INACTIVE = "inactive"


class Confirmation(StrEnum):
    PAID = "paid"
    REFUND_REQUIRED = "refund_required"


class CancelOutcome(StrEnum):
    CANCELLED = "cancelled"
    TOO_LATE = "too_late"
    NOT_CANCELLABLE = "not_cancellable"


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
    # set when a paid booking is cancelled: the payment that must be refunded
    refund_payment_id: str | None = None
    cancelled_at: datetime | None = None
    film_id: int = 1
    requires_code: bool = False
    payment_code: str | None = field(default=None, repr=False)
    code_failures: int = 0
    code_blocked_until: datetime | None = None

    @classmethod
    def hold(
        cls,
        seat_id: int,
        now: datetime,
        seconds: int,
        film_id: int = 1,
        payment_code: str | None = None,
    ) -> "Booking":
        return cls(
            id=uuid4(),
            seat_id=seat_id,
            film_id=film_id,
            status=BookingStatus.HELD,
            created_at=now,
            expires_at=now + timedelta(seconds=seconds),
            is_active=True,
            requires_code=payment_code is not None,
            payment_code=payment_code,
        )

    def _clear_code(self) -> "Booking":
        return replace(self, payment_code=None, code_failures=0, code_blocked_until=None)

    def verify_code(self, code: str, now: datetime) -> tuple["Booking", CodeCheck]:
        current = self.expire(now)
        if current.status != BookingStatus.HELD or current.payment_code is None:
            return current, CodeCheck.INACTIVE
        if self.code_blocked_until and self.code_blocked_until > now:
            return self, CodeCheck.LOCKED
        if len(code) == 10 and code.isascii() and compare_digest(code, current.payment_code):
            return replace(self, code_failures=0, code_blocked_until=None), CodeCheck.VERIFIED
        failures = self.code_failures + 1
        if failures >= 5:
            until = now + timedelta(seconds=30)
            return replace(self, code_failures=0, code_blocked_until=until), CodeCheck.INVALID
        return replace(self, code_failures=failures, code_blocked_until=None), CodeCheck.INVALID

    def expire(self, now: datetime) -> "Booking":
        if not self.is_active:
            return self
        if self.status == BookingStatus.HELD and self.expires_at <= now:
            return replace(self._clear_code(), status=BookingStatus.EXPIRED, is_active=False)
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
            current._clear_code(),
            status=BookingStatus.PAID,
            paid_payment_id=payment_id,
            paid_at=now,
            valid_until=now + timedelta(seconds=ticket_seconds) if ticket_seconds else None,
        )
        return paid, Confirmation.PAID

    def cancel(self, now: datetime, window_seconds: int | None) -> tuple["Booking", CancelOutcome]:
        """Cancel by the buyer or an admin. A held booking frees its seat at once. A paid one is
        cancelled only within `window_seconds` after payment (None = no limit) and keeps the
        payment id, so payment-service can refund it. Repeating a cancel returns the same result."""
        current = self.expire(now)
        if current.status == BookingStatus.CANCELLED or (
            current.status == BookingStatus.REFUNDED and current.refund_payment_id is not None
        ):
            return current, CancelOutcome.CANCELLED
        if current.status == BookingStatus.HELD:
            cancelled = replace(
                current._clear_code(),
                status=BookingStatus.CANCELLED,
                is_active=False,
                cancelled_at=now,
            )
            return cancelled, CancelOutcome.CANCELLED
        if current.status == BookingStatus.PAID and current.paid_at is not None:
            if window_seconds is not None and now - current.paid_at > timedelta(
                seconds=window_seconds
            ):
                return current, CancelOutcome.TOO_LATE
            cancelled = replace(
                current,
                status=BookingStatus.CANCELLED,
                is_active=False,
                refund_payment_id=current.paid_payment_id,
                paid_payment_id=None,
                valid_until=None,
                cancelled_at=now,
            )
            return cancelled, CancelOutcome.CANCELLED
        return current, CancelOutcome.NOT_CANCELLABLE

    def mark_refunded(self) -> "Booking":
        if self.status == BookingStatus.PAID:
            return self
        return replace(self._clear_code(), status=BookingStatus.REFUNDED, is_active=False)
