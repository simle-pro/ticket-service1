from datetime import UTC, datetime, timedelta

from app.domain.models import Booking, BookingStatus, Confirmation

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)


def test_exact_hold_deadline_is_too_late():
    hold = Booking.hold(15, NOW, 300)
    assert hold.expire(hold.expires_at - timedelta(microseconds=1)) == hold
    expired, result = hold.confirm("p", hold.expires_at, 10_800)
    assert result is Confirmation.REFUND_REQUIRED
    assert expired.status is BookingStatus.EXPIRED
    assert not expired.is_active
    assert expired.paid_at is None


def test_ticket_starts_at_payment_and_retains_its_history():
    hold = Booking.hold(15, NOW, 300)
    paid_at = NOW + timedelta(minutes=4)
    paid, result = hold.confirm("p", paid_at, 10_800)
    assert result is Confirmation.PAID
    assert paid.valid_until == paid_at + timedelta(hours=3)
    assert paid.expire(hold.expires_at).is_active
    finished = paid.expire(paid.valid_until)
    assert finished.status is BookingStatus.PAID
    assert not finished.is_active
    assert finished.confirm("p", paid.valid_until, 0) == (finished, Confirmation.PAID)
    assert finished.confirm("extra", paid.valid_until, 0) == (
        finished,
        Confirmation.REFUND_REQUIRED,
    )
    assert finished.mark_refunded() == finished


def test_perpetual_ticket_and_idempotent_confirm():
    hold = Booking.hold(1, NOW, 5)
    paid, _ = hold.confirm("p", NOW, 0)
    assert paid.valid_until is None
    later = NOW + timedelta(days=1000)
    assert paid.expire(later) == paid
    assert paid.confirm("p", later, 1) == (paid, Confirmation.PAID)


def test_refund_is_final():
    refunded = Booking.hold(1, NOW, 5).mark_refunded()
    assert refunded.status is BookingStatus.REFUNDED
    assert not refunded.is_active
    assert refunded.mark_refunded() == refunded
    assert refunded.confirm("late", NOW, 300) == (refunded, Confirmation.REFUND_REQUIRED)
