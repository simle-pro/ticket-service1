"""Cancelling a booking: booking-service frees the seat, payment-service returns the money.

The job row is written before anything else and removed only when both steps are done, so a
crash or a payment-service outage between the two steps is finished by the background retry.
Both calls are idempotent: repeating a cancel returns the same payment id, repeating a refund
does not refund twice.
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.db import CancelJob
from app.deps import Services
from app.upstream import UpstreamDown, body_of

log = logging.getLogger("auth.cancel")

ADVISORY_KEY = 71004


def _token(svc: Services) -> dict[str, str]:
    return {"X-Team-Token": svc.settings.team_token}


async def _forget(svc: Services, booking_id: uuid.UUID) -> None:
    async with svc.sm() as s, s.begin():
        await s.execute(delete(CancelJob).where(CancelJob.booking_id == booking_id))


async def _run(svc: Services, booking_id: uuid.UUID, window: int | None) -> tuple[int, dict[str, Any]]:
    """One attempt. UpstreamDown from booking-service propagates; the job stays."""
    resp = await svc.booking.request(
        "POST", f"/internal/bookings/{booking_id}/cancel", json={"window_seconds": window}, headers=_token(svc)
    )
    data = body_of(resp)
    if resp.status_code != 200:
        await _forget(svc, booking_id)  # too late / nothing to cancel / unknown booking: nothing more to do
        return resp.status_code, data
    payment_id = data.get("payment_id")
    refund = None
    if payment_id:
        try:
            r = await svc.payment.request(
                "POST", f"/internal/bookings/{booking_id}/refund", json={"payment_id": payment_id}, headers=_token(svc)
            )
        except UpstreamDown:
            return 200, {"status": data.get("status"), "refund": "pending"}  # the job stays: retried later
        if r.status_code == 200:
            refund = body_of(r).get("result", "refunding")
        else:
            log.warning("refund of booking %s answered %s: %s", booking_id, r.status_code, r.text[:200])
            refund = "manual"
    await _forget(svc, booking_id)
    return 200, {"status": data.get("status"), "refund": refund}


async def cancel_booking(svc: Services, booking_id: uuid.UUID, window: int | None) -> tuple[int, dict[str, Any]]:
    async with svc.sm() as s, s.begin():
        await s.execute(
            insert(CancelJob)
            .values(booking_id=booking_id, window_seconds=window)
            .on_conflict_do_nothing(index_elements=["booking_id"])
        )
    try:
        return await _run(svc, booking_id, window)
    except UpstreamDown:
        # booking-service did not answer: the user is told to try again, so do not cancel behind their back
        await _forget(svc, booking_id)
        raise


async def retry_once(svc: Services, older_than_seconds: float = 60) -> int:
    async with svc.engine.connect() as conn:
        if not await conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_KEY}):
            return 0
        await conn.commit()
        try:
            async with svc.sm() as s:
                jobs = list(
                    await s.scalars(
                        select(CancelJob)
                        .where(CancelJob.updated_at < datetime.now(UTC) - timedelta(seconds=older_than_seconds))
                        .order_by(CancelJob.updated_at)
                        .limit(50)
                    )
                )
            for job in jobs:
                try:
                    await _run(svc, job.booking_id, job.window_seconds)
                except UpstreamDown:
                    pass
                except Exception:
                    log.exception("cancel retry of %s failed", job.booking_id)
                async with svc.sm() as s, s.begin():
                    await s.execute(
                        update(CancelJob)
                        .where(CancelJob.booking_id == job.booking_id)
                        .values(attempts=CancelJob.attempts + 1, updated_at=func.now())
                    )
            return len(jobs)
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_KEY})
            await conn.commit()


async def retry_forever(svc: Services, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await retry_once(svc)
        except Exception:
            log.exception("cancel retry pass failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=svc.settings.cancel_retry_seconds)
        except TimeoutError:
            pass
