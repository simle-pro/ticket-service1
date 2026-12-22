"""Internal endpoints, only inside the docker network (the proxy never exposes /internal/*).

POST /internal/reset    — clear payment_db (called by booking-service /test/reset)
GET  /internal/payments — newest payments for the admin page (called by auth-service)
"""

import logging
import uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db import set_lock_timeout
from app.models import Payment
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
                await s.execute(text("TRUNCATE payments, webhook_log, outgoing_log RESTART IDENTITY"))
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
