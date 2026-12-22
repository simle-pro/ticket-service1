import asyncio

from sqlalchemy import select

from app.models import OutgoingLog, Payment, WebhookLog


async def payments(svc, booking_id=None):
    async with svc.sm() as s:
        q = select(Payment).order_by(Payment.created_at)
        if booking_id is not None:
            q = q.where(Payment.booking_id == booking_id)
        return (await s.scalars(q)).all()


async def flush_logs(svc):
    """Booking-call log rows are written in the background; wait for them."""
    for client in (svc.booking, svc.gateway):
        await client._batch_log.flush()


async def outgoing(svc):
    await flush_logs(svc)
    async with svc.sm() as s:
        return (await s.scalars(select(OutgoingLog).order_by(OutgoingLog.id))).all()


async def webhooks(svc):
    async with svc.sm() as s:
        return (await s.scalars(select(WebhookLog).order_by(WebhookLog.id))).all()
