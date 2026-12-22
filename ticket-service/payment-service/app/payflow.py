"""External part of POST /bookings/{id}/pay: create the payment at the gateway exactly once."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import set_lock_timeout
from app.gateway import FAILED, PENDING, REFUNDED, ExternalPayment, GatewayRejected
from app.gateway import SUCCEEDED as GW_SUCCEEDED
from app.http import UpstreamUnavailable
from app.models import CREATING, PROCESSING, Payment
from app.services import Services

log = logging.getLogger("payment.pay")


async def known_external_ids(svc: Services, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    async with svc.sm() as s:
        rows = await s.scalars(select(Payment.external_payment_id).where(Payment.external_payment_id.in_(ids)))
        return set(rows)


async def pick_unlinked(svc: Services, items: list[ExternalPayment]) -> ExternalPayment | None:
    """An external payment of this order that no local payment row knows yet (failed ones are ignored)."""
    candidates = [i for i in items if i.status not in (FAILED, REFUNDED)]
    known = await known_external_ids(svc, [i.id for i in candidates])
    unlinked = [i for i in candidates if i.id not in known]
    unlinked.sort(key=lambda i: i.status != "succeeded")  # a succeeded one first
    return unlinked[0] if unlinked else None


async def attach_external(svc: Services, payment_id: uuid.UUID, external_id: str) -> bool:
    """Save external_payment_id on our row: creating -> processing. Never moves a payment backwards.

    Returns True if the row is linked to external_id (now or already before)."""
    try:
        async with svc.sm() as s, s.begin():
            await set_lock_timeout(s, svc.settings.lock_timeout_ms)
            p = await s.get(Payment, payment_id, with_for_update=True)
            if p is None:  # removed by /internal/reset
                return False
            if p.external_payment_id == external_id:
                return True  # a webhook was faster and already linked it
            if p.external_payment_id is not None or p.status != CREATING:
                return False
            p.external_payment_id = external_id
            p.status = PROCESSING
        return True
    except IntegrityError:  # this external id is already stored on another row
        return False


async def mark_failed_if_creating(svc: Services, payment_id: uuid.UUID) -> None:
    async with svc.sm() as s, s.begin():
        await set_lock_timeout(s, svc.settings.lock_timeout_ms)
        p = await s.get(Payment, payment_id, with_for_update=True)
        if p is not None and p.status == CREATING and p.external_payment_id is None:
            p.status = "failed"


async def start_external_payment(svc: Services, payment_id: uuid.UUID, booking_id: uuid.UUID) -> str:
    """POST /payments once. If the answer is lost, look at GET /payments?order_id= before any retry.

    Result: 'linked' | 'rejected' | 'unknown' (left in 'creating', the reconciler will finish it)."""
    order_id = str(booking_id)
    for _attempt in range(2):
        try:
            ext = await svc.gateway.create_payment(order_id)
        except GatewayRejected:
            await mark_failed_if_creating(svc, payment_id)
            return "rejected"
        except UpstreamUnavailable:
            # The payment may or may not exist at the gateway. Never create a second one blindly.
            try:
                items = await svc.gateway.list_payments(order_id)
            except UpstreamUnavailable:
                return "unknown"
            ext = await pick_unlinked(svc, items)
            if ext is None:
                # the gateway confirmed that it has no payment for this attempt -> a retry is not blind
                continue
        if not await attach_external(svc, payment_id, ext.id):
            # our row is linked to another external payment (or gone): remember this one too, so its money
            # is never lost (succeeded -> confirm/refund, otherwise watched by the reconciler)
            from app.processing import record_unlinked_external

            log.warning("external payment %s for booking %s was not linked to %s", ext.id, booking_id, payment_id)
            await record_unlinked_external(svc, booking_id, ext.id, ext.status)
            if ext.status == GW_SUCCEEDED:
                from app.processing import handle_gateway_result

                await handle_gateway_result(svc, booking_id=booking_id, external_payment_id=ext.id, status=ext.status)
            return "unknown"
        if ext.status != PENDING:
            from app.processing import handle_gateway_result  # imported lazily: processing imports payflow

            await handle_gateway_result(svc, booking_id=booking_id, external_payment_id=ext.id, status=ext.status)
        return "linked"
    return "unknown"
