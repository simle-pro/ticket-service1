"""Background reconciliation (TZ 6.4, rules 6 and 7).

Every RECONCILE_INTERVAL_SECONDS:
  1. payments in creating/processing older than RECONCILE_AFTER_SECONDS -> ask the gateway
     (GET /payments?order_id=) and apply the answer with the SAME function the webhook uses.
     Covers lost webhooks and a crash in the middle of /pay.
  2. payments whose next step did not finish (confirm, refund, mark-refunded) -> run it again.

Only one reconciler works at a time, even with several uvicorn workers (pg_try_advisory_lock).
Times are compared with the database clock (now()), never with Python's.
"""

import asyncio
import logging
import uuid
from collections import Counter

from sqlalchemy import and_, or_, select, text

from app.gateway import PENDING, SUCCEEDED as GW_SUCCEEDED
from app.http import UpstreamUnavailable
from app.models import ACTIVE_STATUSES, CREATING, REFUNDED, SUCCEEDED, Payment
from app.payflow import attach_external, known_external_ids, mark_failed_if_creating, pick_unlinked
from app.processing import advance, handle_gateway_result
from app.services import Services

log = logging.getLogger("payment.reconciler")

ADVISORY_KEY = 727002
BATCH = 200


def _older_than(column, seconds: float):
    return column <= text("now() - make_interval(secs => :age)").bindparams(age=float(seconds))


async def _stale_active(svc: Services) -> list[Payment]:
    async with svc.sm() as s:
        rows = await s.scalars(
            select(Payment)
            .where(Payment.status.in_(ACTIVE_STATUSES), _older_than(Payment.updated_at, svc.settings.reconcile_after_seconds))
            .order_by(Payment.updated_at)
            .limit(BATCH)
        )
        return list(rows)


async def _creating_too_long(svc: Services, payment_id: uuid.UUID) -> bool:
    async with svc.sm() as s:
        return bool(
            await s.scalar(
                select(Payment.id).where(
                    Payment.id == payment_id,
                    Payment.status == CREATING,
                    _older_than(Payment.created_at, svc.settings.creating_fail_after_seconds),
                )
            )
        )


async def _unfinished(svc: Services) -> list[uuid.UUID]:
    """succeeded but not confirmed, refund pending, or booking not yet told about the refund."""
    async with svc.sm() as s:
        rows = await s.scalars(
            select(Payment.id)
            .where(
                or_(
                    and_(Payment.status == SUCCEEDED, Payment.counted.is_(False)),
                    and_(Payment.status == REFUNDED, Payment.booking_marked_refunded.is_(False)),
                ),
                _older_than(Payment.updated_at, svc.settings.reconcile_after_seconds),
            )
            .order_by(Payment.updated_at)
            .limit(BATCH)
        )
        return list(rows)


async def _reconcile_active(svc: Services, p: Payment, stats: Counter) -> None:
    try:
        items = await svc.gateway.list_payments(str(p.booking_id))
    except UpstreamUnavailable:
        stats["gateway_unavailable"] += 1
        return

    if p.external_payment_id is not None:
        match = next((i for i in items if i.id == p.external_payment_id), None)
        if match is not None and match.status != PENDING:
            r = await handle_gateway_result(
                svc, booking_id=p.booking_id, external_payment_id=match.id, status=match.status
            )
            stats[f"active:{r}"] += 1
    else:
        # crashed (or timed out) between inserting 'creating' and saving the external id
        ext = await pick_unlinked(svc, items)
        if ext is not None:
            if ext.status == PENDING:
                await attach_external(svc, p.id, ext.id)
                stats["creating:linked"] += 1
            else:
                r = await handle_gateway_result(
                    svc, booking_id=p.booking_id, external_payment_id=ext.id, status=ext.status
                )
                stats[f"creating:{r}"] += 1
        elif await _creating_too_long(svc, p.id):
            # the gateway has no payment for it: it was never created -> failed, the user may /pay again
            await mark_failed_if_creating(svc, p.id)
            stats["creating:failed"] += 1

    # succeeded external payments of this order that no row knows (duplicates): pay or refund them
    succeeded = [i for i in items if i.status == GW_SUCCEEDED]
    known = await known_external_ids(svc, [i.id for i in succeeded])
    for item in succeeded:
        if item.id not in known:
            r = await handle_gateway_result(svc, booking_id=p.booking_id, external_payment_id=item.id, status=item.status)
            stats[f"orphan:{r}"] += 1


async def reconcile_once(svc: Services) -> Counter:
    stats: Counter = Counter()
    for p in await _stale_active(svc):
        try:
            await _reconcile_active(svc, p, stats)
        except Exception:
            log.exception("reconcile of payment %s failed", p.id)
            stats["error"] += 1
    for pid in await _unfinished(svc):
        try:
            stats[f"unfinished:{await advance(svc, pid, GW_SUCCEEDED)}"] += 1
        except Exception:
            log.exception("reconcile of payment %s failed", pid)
            stats["error"] += 1
    return stats


async def reconcile_cycle(svc: Services) -> Counter | None:
    """One pass under an advisory lock; returns None if another worker is reconciling right now."""
    async with svc.engine.connect() as conn:
        got = await conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_KEY})
        await conn.commit()
        if not got:
            return None
        try:
            return await reconcile_once(svc)
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_KEY})
            await conn.commit()


async def run_forever(svc: Services, stop: asyncio.Event) -> None:
    log.info("reconciler started, every %ss", svc.settings.reconcile_interval_seconds)
    while not stop.is_set():
        try:
            stats = await reconcile_cycle(svc)
            if stats:
                log.info("reconcile: %s", dict(stats))
        except Exception:
            log.exception("reconcile cycle failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=svc.settings.reconcile_interval_seconds)
        except TimeoutError:
            pass
