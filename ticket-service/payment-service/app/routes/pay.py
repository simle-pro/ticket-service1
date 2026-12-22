"""POST /bookings/{id}/pay (TZ 6.2, rule 4)."""

import asyncio
import logging
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.booking_client import public_booking
from app.http import UpstreamUnavailable
from app.models import CREATING, Payment
from app.payflow import start_external_payment
from app.services import Services
from app.timeutil import parse_utc, utcnow

router = APIRouter()
log = logging.getLogger("payment.pay")


def _is_payable(booking: dict) -> bool:
    if booking.get("status") != "held":
        return False
    expires_at = parse_utc(booking.get("expires_at"))
    return expires_at is None or expires_at > utcnow()


@router.post("/bookings/{booking_id}/pay", status_code=202)
async def pay(booking_id: str, request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    try:
        bid = uuid.UUID(booking_id)
    except ValueError:
        return JSONResponse(status_code=404, content={"detail": "booking not found"})

    loop = asyncio.get_running_loop()
    deadline = loop.time() + svc.settings.pay_budget_seconds  # the whole request stays < 30 s (rule 6)

    try:
        async with asyncio.timeout_at(deadline):
            # 1. ask booking-service
            try:
                booking = await svc.booking.get_booking(bid)
            except UpstreamUnavailable:
                return JSONResponse(status_code=409, content={"detail": "booking service unavailable, retry later"})
            if booking is None:
                return JSONResponse(status_code=404, content={"detail": "booking not found"})
            if not _is_payable(booking):
                return JSONResponse(
                    status_code=409, content={"detail": "booking is not held", "booking": public_booking(booking)}
                )

            # 2. one payment in progress per booking: the partial unique index decides, not Python code
            payment_id = uuid.uuid4()
            try:
                async with svc.sm() as s:
                    s.add(Payment(id=payment_id, booking_id=bid, status=CREATING))
                    await s.commit()  # committed BEFORE any external call and before the answer
            except IntegrityError:
                return JSONResponse(status_code=202, content=public_booking(booking))  # already paying: no new charge
            except SQLAlchemyError:  # DB overloaded / unavailable: nothing was charged, the client may retry
                log.exception("could not insert payment for booking %s", bid)
                return JSONResponse(status_code=409, content={"detail": "payment service busy, retry later"})
    except TimeoutError:  # nothing inserted yet -> nothing charged
        return JSONResponse(status_code=409, content={"detail": "payment service busy, retry later"})

    # 3. external payment, bounded in time; on any problem the row stays 'creating' for the reconciler
    budget = min(svc.settings.pay_external_budget_seconds, max(deadline - loop.time(), 0.1))
    try:
        async with asyncio.timeout(budget):
            await start_external_payment(svc, payment_id, bid)
    except Exception:
        log.exception("external part of /pay for booking %s did not finish; reconciler will resolve it", bid)

    # 4. 202 + booking
    return JSONResponse(status_code=202, content=public_booking(booking))
