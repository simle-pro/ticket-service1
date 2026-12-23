"""Internal endpoints, only inside the docker network (the proxy never exposes /internal/*).

POST /internal/reset    — clear payment_db (called by booking-service /test/reset)
GET  /internal/payments — newest payments for the admin page (called by auth-service)
POST /internal/bookings/{id}/refund — refund the payment of a booking cancelled by the buyer
"""

import logging
import uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db import set_lock_timeout
from app.gateway import SUCCEEDED as GW_SUCCEEDED
from app.models import CREATING, PROCESSING, REFUNDED, SUCCEEDED, DemoWallet, Payment
from app.processing import advance
from app.security import token_ok
from app.services import Services

router = APIRouter(prefix="/internal")
log = logging.getLogger("payment.internal")


@router.post("/reset")
async def reset(request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return JSONResponse(status_code=401, content={"detail": "invalid token"})
    for attempt in range(3):
        try:
            async with svc.sm() as s, s.begin():
                # TRUNCATE needs an exclusive lock; never wait forever behind a payment being processed
                await set_lock_timeout(s, 5000)
                await s.execute(text("TRUNCATE payments, demo_top_ups, demo_wallets, webhook_log, outgoing_log RESTART IDENTITY"))
            return JSONResponse(status_code=200, content={"status": "ok"})
        except DBAPIError:
            log.warning("reset attempt %s could not get the lock", attempt + 1)
    return JSONResponse(status_code=409, content={"detail": "busy, retry"})


@router.get("/payments")
async def list_payments(
    request: Request,
    limit: int = Query(200, ge=1, le=1000),
    booking_id: str | None = None,
) -> JSONResponse:
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return JSONResponse(status_code=401, content={"detail": "invalid token"})
    query = select(Payment).order_by(Payment.created_at.desc(), Payment.id).limit(limit)
    if booking_id is not None:
        try:
            query = query.where(Payment.booking_id == uuid.UUID(booking_id))
        except ValueError:
            return JSONResponse(status_code=200, content={"payments": []})
    try:
        async with svc.sm() as s:
            rows = (await s.scalars(query)).all()
    except DBAPIError:
        log.warning("payments list failed")
        return JSONResponse(status_code=503, content={"detail": "database unavailable, retry"})
    return JSONResponse(
        status_code=200,
        content={
            "payments": [
                {
                    "id": str(p.id),
                    "booking_id": str(p.booking_id),
                    "external_payment_id": p.external_payment_id,
                    "status": p.status,
                    "is_demo": p.is_demo,
                    "counted": p.counted,
                    "needs_refund": p.needs_refund,
                    "booking_marked_refunded": p.booking_marked_refunded,
                    "created_at": p.created_at.isoformat().replace("+00:00", "Z"),
                    "updated_at": p.updated_at.isoformat().replace("+00:00", "Z"),
                }
                for p in rows
            ]
        },
    )


@router.get("/bookings/{booking_id}/payment-status")
async def payment_status(booking_id: uuid.UUID, request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return JSONResponse(status_code=401, content={"detail": "invalid token"})
    query = (
        select(Payment, DemoWallet.last4)
        .outerjoin(DemoWallet, DemoWallet.user_id == Payment.wallet_id)
        .where(Payment.booking_id == booking_id)
        .order_by(Payment.counted.desc(), Payment.created_at.desc(), Payment.id.desc())
        .limit(1)
    )
    try:
        async with svc.sm() as session:
            row = (await session.execute(query)).first()
    except DBAPIError:
        return JSONResponse(status_code=503, content={"detail": "database unavailable, retry"})
    if row is None:
        return JSONResponse(content={"payment_status": None, "is_demo": svc.settings.demo_enabled, "receipt": None})
    payment, last4 = row
    status = payment.status
    if status == CREATING or (status == SUCCEEDED and not payment.counted):
        status = PROCESSING
    receipt = None
    if payment.counted and payment.wallet_id is not None:
        receipt = {
            "payment_id": str(payment.id),
            "booking_id": str(payment.booking_id),
            "amount": payment.amount,
            "currency": "TJS",
            "last4": last4,
            "paid_at": payment.created_at.isoformat().replace("+00:00", "Z"),
        }
    return JSONResponse(content={"payment_status": status, "is_demo": payment.is_demo, "receipt": receipt})


@router.post("/bookings/{booking_id}/refund")
async def refund_cancelled(booking_id: str, request: Request) -> JSONResponse:
    """booking-service has already cancelled the paid booking and gave us its payment id.
    The counted payment becomes 'needs refund'; the usual refund steps (gateway refund, then
    mark-refunded) run now and, if anything is down, by the reconciler later. Idempotent."""
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return JSONResponse(status_code=401, content={"detail": "invalid token"})
    try:
        body = await request.json()
        bid = uuid.UUID(booking_id)
        pid = uuid.UUID(str(body.get("payment_id")))
    except (ValueError, AttributeError):
        return JSONResponse(status_code=404, content={"detail": "payment not found"})
    try:
        async with svc.sm() as s, s.begin():
            await set_lock_timeout(s, svc.settings.lock_timeout_ms)
            p = await s.get(Payment, pid, with_for_update=True, populate_existing=True)
            if p is None or p.booking_id != bid:
                return JSONResponse(status_code=404, content={"detail": "payment not found"})
            if p.status == SUCCEEDED and p.counted:
                p.counted, p.needs_refund = False, True
            elif not (p.status == SUCCEEDED and p.needs_refund) and p.status != REFUNDED:
                return JSONResponse(status_code=409, content={"detail": f"payment is {p.status}"})
    except DBAPIError:
        return JSONResponse(status_code=503, content={"detail": "database busy, retry"})
    result = await advance(svc, pid, GW_SUCCEEDED)  # best effort now; the reconciler finishes it
    async with svc.sm() as s:
        p = await s.get(Payment, pid)
    state = "refunded" if p is not None and p.status == REFUNDED else "refunding"
    return JSONResponse(status_code=200, content={"result": state, "step": result})
