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

from sqlalchemy import and_, func, or_, select, text, update

from app.gateway import PENDING, SUCCEEDED as GW_SUCCEEDED
from app.http import UpstreamUnavailable
from app.models import ACTIVE_STATUSES, CREATING, FAILED, REFUNDED, SUCCEEDED, Payment
from app.payflow import attach_external, known_external_ids, mark_failed_if_creating, pick_unlinked
from app.processing import advance, handle_gateway_result, record_unlinked_external
from app.services import Services

log = logging.getLogger("payment.reconciler")

ADVISORY_KEY = 727002
BATCH = 200
WATCH_FAILED_SECONDS = 900  # failed payments with an external id are re-checked for 15 minutes
CYCLE_LIMIT_SECONDS = 60  # one pass never runs longer than this
GATEWAY_FAILS_PER_CYCLE = 3  # gateway down: stop asking it until the next pass


async def _touch(svc: Services, payment_id: uuid.UUID) -> None:
    """Move a visited row to the end of the queue, so rows that stay unresolved cannot block newer ones."""
    async with svc.sm() as s, s.begin():
        await s.execute(update(Payment).where(Payment.id == payment_id).values(updated_at=func.now()))


def _older_than(column, seconds: float):
    return column <= text("now() - make_interval(secs => :age)").bindparams(age=float(seconds))


async def _stale_active(svc: Services) -> list[Payment]:
    if svc.settings.demo_enabled:
        return []  # Demo debits are committed directly as succeeded.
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
                Payment.is_demo if svc.settings.demo_enabled else True,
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


async def _watched_failed_bookings(svc: Services) -> list[uuid.UUID]:
    """Bookings with recent 'failed' payments that have an external id: a late success must not be lost."""
    if svc.settings.demo_enabled:
        return []
    async with svc.sm() as s:
        rows = await s.scalars(
            select(Payment.booking_id)
            .where(
                Payment.status == FAILED,
                Payment.external_payment_id.is_not(None),
                Payment.created_at > text("now() - make_interval(secs => :w)").bindparams(w=float(WATCH_FAILED_SECONDS)),
                _older_than(Payment.updated_at, svc.settings.reconcile_after_seconds),
            )
            .distinct()
            .limit(BATCH)
        )
        return list(rows)


async def _apply_all_items(svc: Services, booking_id: uuid.UUID, items, stats: Counter) -> None:
    """Every external payment of the order ends up in a row; every succeeded one is paid or refunded."""
    known = await known_external_ids(svc, [i.id for i in items])
    for item in items:
        if item.id not in known:
            if item.status == GW_SUCCEEDED:
                r = await handle_gateway_result(svc, booking_id=booking_id, external_payment_id=item.id, status=item.status)
                stats[f"orphan:{r}"] += 1
            else:
                await record_unlinked_external(svc, booking_id, item.id, item.status)
                stats["orphan:recorded"] += 1
        elif item.status == GW_SUCCEEDED:
            # known: handle_gateway_result is a no-op for final rows, revives a wrongly failed one (D-P13)
            r = await handle_gateway_result(svc, booking_id=booking_id, external_payment_id=item.id, status=item.status)
            if r != "already_final":
                stats[f"known:{r}"] += 1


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

    # all other external payments of this order (duplicates, late successes)
    try:
        items = await svc.gateway.list_payments(str(p.booking_id))
    except UpstreamUnavailable:
        return
    await _apply_all_items(svc, p.booking_id, items, stats)


def _gateway_down(stats: Counter) -> bool:
    return stats["gateway_unavailable"] >= GATEWAY_FAILS_PER_CYCLE


async def reconcile_once(svc: Services) -> Counter:
    stats: Counter = Counter()
    for p in await _stale_active(svc):
        if _gateway_down(stats):
            break
        try:
            await _reconcile_active(svc, p, stats)
        except Exception:
            log.exception("reconcile of payment %s failed", p.id)
            stats["error"] += 1
        await _touch(svc, p.id)
    for booking_id in await _watched_failed_bookings(svc):
        if _gateway_down(stats):
            break
        try:
            items = await svc.gateway.list_payments(str(booking_id))
            await _apply_all_items(svc, booking_id, items, stats)
        except UpstreamUnavailable:
            stats["gateway_unavailable"] += 1
        except Exception:
            log.exception("reconcile of failed payments of booking %s failed", booking_id)
            stats["error"] += 1
    for pid in await _unfinished(svc):
        try:
            stats[f"unfinished:{await advance(svc, pid, GW_SUCCEEDED)}"] += 1
        except Exception:
            log.exception("reconcile of payment %s failed", pid)
            stats["error"] += 1
        await _touch(svc, pid)
    return stats


async def reconcile_cycle(svc: Services) -> Counter | None:
    """One pass under an advisory lock; returns None if another worker is reconciling right now."""
    async with svc.engine.connect() as conn:
        got = await conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_KEY})
        await conn.commit()
        if not got:
            return None
        try:
            async with asyncio.timeout(CYCLE_LIMIT_SECONDS):
                return await reconcile_once(svc)
        except TimeoutError:
            log.warning("reconcile pass hit the %ss limit; continuing next pass", CYCLE_LIMIT_SECONDS)
            return Counter(timeout=1)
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
