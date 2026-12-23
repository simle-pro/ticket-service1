"""The ONE function that applies a payment result from the gateway.

Used by POST /webhooks/payment, by /pay (when POST /payments already returns a final status)
and by the reconciler. Because all three go through the same code, a duplicate, late or lost
webhook ends in the same state.

State machine of a payment row (status, counted, needs_refund, booking_marked_refunded):

  creating/processing --gateway failed-----------------------------> failed                      (final)
  creating/processing --gateway succeeded--> confirm in booking-service
        paid            -> succeeded, counted=true                                                (final)
        refund_required -> succeeded, needs_refund=true
                              --POST /refunds--> refunded
                                                   --mark-refunded--> booking_marked_refunded=true (final)

Every step is its own transaction with SELECT ... FOR UPDATE on the payment row, so two webhooks
(or a webhook and the reconciler) for the same payment run one after another, and the second one
sees the first one's result. Every change is committed before the caller answers anybody.
"""

import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.booking_client import PAID
from app.db import set_lock_timeout
from app.gateway import FAILED as GW_FAILED
from app.gateway import REFUNDED as GW_REFUNDED
from app.gateway import SUCCEEDED as GW_SUCCEEDED
from app.gateway import GatewayRejected
from app.http import UpstreamUnavailable
from app.models import ACTIVE_STATUSES, FAILED, PROCESSING, REFUNDED, SUCCEEDED, DemoWallet, Payment
from app.services import Services

log = logging.getLogger("payment.processing")

MAX_STEPS = 5


def is_final(p: Payment) -> bool:
    """Nothing is left to do with this payment."""
    return (
        p.status == FAILED
        or (p.status == SUCCEEDED and p.counted)
        or (p.status == REFUNDED and p.booking_marked_refunded)
    )


async def _lock(s: AsyncSession, svc: Services, payment_id: uuid.UUID) -> Payment | None:
    await set_lock_timeout(s, svc.settings.lock_timeout_ms)
    return await s.get(Payment, payment_id, with_for_update=True, populate_existing=True)


# --------------------------------------------------------------------------- resolve
async def _resolve_payment(
    svc: Services, booking_id: uuid.UUID, external_id: str | None, gw_status: str
) -> uuid.UUID | None:
    """Find our payment row for a gateway result: by external_payment_id, else by order_id (booking)."""
    if external_id:
        async with svc.sm() as s:
            pid = await s.scalar(select(Payment.id).where(Payment.external_payment_id == external_id))
        if pid is not None:
            return pid

    async with svc.sm() as s:
        # The webhook can come before /pay saved external_payment_id: take the active payment of the booking.
        async with s.begin():
            await set_lock_timeout(s, svc.settings.lock_timeout_ms)
            active = await s.scalar(
                select(Payment)
                .where(Payment.booking_id == booking_id, Payment.status.in_(ACTIVE_STATUSES))
                .with_for_update()
            )
            if active is not None and (external_id is None or active.external_payment_id is None):
                if external_id is not None:
                    active.external_payment_id = external_id
                    active.status = PROCESSING
                return active.id

    if external_id is None:
        # no id in the message: the latest payment of the booking (a final one just stays as it is)
        async with svc.sm() as s:
            return await s.scalar(
                select(Payment.id).where(Payment.booking_id == booking_id).order_by(Payment.created_at.desc()).limit(1)
            )

    # An external payment we never linked (e.g. the gateway created a duplicate). We record it anyway:
    # succeeded -> goes through confirm -> refund like any other payment (rule 7);
    # pending/failed -> stored as 'failed' with its external id, so a later 'succeeded' for it is not lost (D-P13)
    # and the reconciler keeps an eye on it.
    return await record_unlinked_external(svc, booking_id, external_id, gw_status)


async def record_unlinked_external(
    svc: Services, booking_id: uuid.UUID, external_id: str, gw_status: str
) -> uuid.UUID | None:
    status = SUCCEEDED if gw_status == GW_SUCCEEDED else FAILED
    try:
        async with svc.sm() as s, s.begin():
            row = Payment(id=uuid.uuid4(), booking_id=booking_id, external_payment_id=external_id, status=status)
            s.add(row)
        log.warning("recorded unlinked external payment %s (%s) for booking %s", external_id, gw_status, booking_id)
        return row.id
    except IntegrityError:  # a parallel duplicate recorded it first
        async with svc.sm() as s:
            return await s.scalar(select(Payment.id).where(Payment.external_payment_id == external_id))


# --------------------------------------------------------------------------- steps
async def _confirm(svc: Services, s: AsyncSession, p: Payment) -> tuple[str, bool]:
    """Ask booking-service to sell the seat for this payment. Row lock is held during the call."""
    try:
        result = await svc.booking.confirm(p.booking_id, p.id)
    except UpstreamUnavailable:
        return "confirm_deferred", False  # nothing changed; reconciler retries
    if result == PAID:
        other_counted = await s.scalar(
            select(Payment.id).where(Payment.booking_id == p.booking_id, Payment.counted, Payment.id != p.id)
        )
        if other_counted is None:
            p.status, p.counted, p.needs_refund = SUCCEEDED, True, False
            return "paid", False
    # refund_required, booking not found, or (defensive) booking already counted for another payment
    p.status, p.counted, p.needs_refund = SUCCEEDED, False, True
    return "refund_required", True


async def _find_external_for_refund(svc: Services, p: Payment) -> str | None:
    """A succeeded row without external id (webhook came without payment_id): look it up at the gateway."""
    from app.payflow import pick_unlinked

    try:
        items = await svc.gateway.list_payments(str(p.booking_id))
    except UpstreamUnavailable:
        return None
    ext = await pick_unlinked(svc, [i for i in items if i.status == GW_SUCCEEDED])
    return ext.id if ext else None


async def _refund(svc: Services, s: AsyncSession, p: Payment) -> tuple[str, bool]:
    if p.is_demo:
        # The locked payment transitions to refunded in the same transaction
        # as this credit. A retry can only mark the booking as refunded.
        if p.wallet_id is not None:
            await s.execute(
                update(DemoWallet)
                .where(DemoWallet.user_id == p.wallet_id)
                .values(balance=DemoWallet.balance + p.amount)
            )
        p.status = REFUNDED
        return "refunded_in_demo", True
    if svc.settings.demo_enabled:
        return "refund_deferred", False
    if p.external_payment_id is None:
        ext = await _find_external_for_refund(svc, p)
        if ext is None:
            return "refund_deferred", False
        p.external_payment_id = ext
    try:
        await svc.gateway.refund(p.external_payment_id)
    except (UpstreamUnavailable, GatewayRejected):
        return "refund_deferred", False  # still needs_refund=true; reconciler retries
    p.status = REFUNDED
    return "refunded_at_gateway", True


async def _mark_refunded(svc: Services, p: Payment) -> tuple[str, bool]:
    try:
        await svc.booking.mark_refunded(p.booking_id, p.id)  # 'ok' or 'not_found': both are done for us
    except UpstreamUnavailable:
        return "mark_refunded_deferred", False
    p.booking_marked_refunded = True
    return "refund_done", False


async def _step(
    svc: Services, payment_id: uuid.UUID, gw_status: str, named_external_id: str | None
) -> tuple[str, bool]:
    """One transaction. Returns (result, continue?)."""
    async with svc.sm() as s, s.begin():
        p = await _lock(s, svc, payment_id)
        if p is None:
            return "payment_not_found", False

        # A payment we already gave up on (e.g. reconciler: 'creating' too long) turned out to be paid:
        # the money is taken, so it must go through confirm/refund like any other (rule 7).
        # Only when the gateway named exactly this external payment.
        if (
            p.status == FAILED
            and gw_status == GW_SUCCEEDED
            and p.external_payment_id is not None
            and p.external_payment_id == named_external_id
        ):
            p.status = SUCCEEDED
            return await _confirm(svc, s, p)

        if is_final(p):
            return "already_final", False  # duplicate webhook: nothing changes (rule 5)

        if p.status in ACTIVE_STATUSES:
            if gw_status in (GW_FAILED, GW_REFUNDED):
                p.status = FAILED  # booking is not touched, /pay may be called again
                return "failed", False
            if gw_status != GW_SUCCEEDED:
                return "pending", False
            return await _confirm(svc, s, p)

        if p.status == SUCCEEDED and not p.counted and not p.needs_refund:
            return await _confirm(svc, s, p)
        if p.status == SUCCEEDED and p.needs_refund:
            return await _refund(svc, s, p)
        if p.status == REFUNDED and not p.booking_marked_refunded:
            return await _mark_refunded(svc, p)
        return "noop", False


async def advance(
    svc: Services, payment_id: uuid.UUID, gw_status: str, named_external_id: str | None = None
) -> str:
    result = "noop"
    for _ in range(MAX_STEPS):
        try:
            result, more = await _step(svc, payment_id, gw_status, named_external_id)
        except SQLAlchemyError as exc:  # lock_timeout, deadlock, pool timeout, DB trouble: the reconciler retries
            log.warning("payment %s step failed: %s", payment_id, type(exc).__name__)
            return "busy"
        if not more:
            break
    return result


async def handle_gateway_result(
    svc: Services, *, booking_id: uuid.UUID, external_payment_id: str | None, status: str
) -> str:
    """Apply a gateway result (status already normalized: succeeded / failed / refunded / pending)."""
    try:
        pid = await _resolve_payment(svc, booking_id, external_payment_id, status)
    except SQLAlchemyError:
        log.warning("could not resolve payment for booking %s", booking_id)
        return "busy"
    if pid is None:
        return "unknown_payment"
    return await advance(svc, pid, status, external_payment_id)
