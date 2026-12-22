from datetime import UTC, datetime, timedelta

from app.domain.models import Booking, BookingStatus, CancelOutcome, Confirmation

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


def test_cancel_held_frees_and_repeats():
    hold = Booking.hold(3, NOW, 300)
    cancelled, outcome = hold.cancel(NOW + timedelta(seconds=10), 1200)
    assert outcome is CancelOutcome.CANCELLED
    assert cancelled.status is BookingStatus.CANCELLED and not cancelled.is_active
    assert cancelled.refund_payment_id is None
    assert cancelled.cancel(NOW + timedelta(hours=5), 0) == (cancelled, CancelOutcome.CANCELLED)
    # a payment that arrives after the cancel is refunded
    assert cancelled.confirm("late", NOW, 300)[1] is Confirmation.REFUND_REQUIRED
    assert cancelled.mark_refunded().status is BookingStatus.REFUNDED


def test_cancel_paid_only_inside_the_window():
    paid, _ = Booking.hold(3, NOW, 300).confirm("p1", NOW, 10_800)
    assert paid.cancel(NOW + timedelta(minutes=20, seconds=1), 1200) == (
        paid,
        CancelOutcome.TOO_LATE,
    )
    cancelled, outcome = paid.cancel(NOW + timedelta(minutes=20), 1200)
    assert outcome is CancelOutcome.CANCELLED
    assert cancelled.refund_payment_id == "p1" and cancelled.paid_payment_id is None
    assert cancelled.paid_at == NOW and cancelled.valid_until is None
    refunded = cancelled.mark_refunded()
    assert refunded.status is BookingStatus.REFUNDED and refunded.refund_payment_id == "p1"
    assert refunded.cancel(NOW + timedelta(days=1), 1200) == (refunded, CancelOutcome.CANCELLED)
    # an admin has no time limit
    assert paid.cancel(NOW + timedelta(days=1), None)[1] is CancelOutcome.CANCELLED


def test_expired_and_late_refunds_cannot_be_cancelled():
    hold = Booking.hold(3, NOW, 5)
    assert hold.cancel(NOW + timedelta(seconds=5), None)[1] is CancelOutcome.NOT_CANCELLABLE
    refunded = hold.mark_refunded()
    assert refunded.cancel(NOW, None)[1] is CancelOutcome.NOT_CANCELLABLE
