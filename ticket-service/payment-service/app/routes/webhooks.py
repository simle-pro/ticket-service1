"""POST /webhooks/payment (TZ 6.3, rules 4 and 5)."""

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app import outlog
from app.gateway import PENDING, extract_payment_id, normalize_status
from app.http import UpstreamUnavailable
from app.models import Payment
from app.processing import handle_gateway_result
from app.security import token_ok
from app.services import Services

router = APIRouter()
log = logging.getLogger("payment.webhook")


@router.post("/webhooks/payment")
async def payment_webhook(request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    raw = await request.body()

    # 1. FIRST write the webhook to the log (even an unauthorized or broken one)
    log_id = await outlog.webhook_received(
        svc.log_sm,
        headers=dict(request.headers),
        body=raw,
        remote_addr=request.client.host if request.client else None,
    )

    async def answer(code: int, result: str, authorized: bool = True) -> JSONResponse:
        await outlog.webhook_finished(svc.log_sm, log_id, token_ok=authorized, status=code, result=result)
        return JSONResponse(status_code=code, content={"status": "ok" if code == 200 else "error", "result": result})

    # 2. token
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return await answer(401, "invalid token", authorized=False)

    if svc.settings.demo_enabled:
        return await answer(409, "external webhooks disabled in demo mode")

    try:
        data = json.loads(raw)
    except ValueError:
        return await answer(400, "invalid json")
    if not isinstance(data, dict):
        return await answer(400, "body must be an object")

    external_id = extract_payment_id(data)
    status = normalize_status(data.get("status"))
    order = data.get("order_id")
    if order in (None, "") and external_id:  # no order_id: take it from our payment row
        try:
            async with svc.sm() as s:
                order = await s.scalar(select(Payment.booking_id).where(Payment.external_payment_id == external_id))
        except Exception:
            log.exception("payment lookup failed")
            return await answer(200, "error_deferred")
    if order in (None, ""):
        return await answer(400, "order_id required")

    try:
        booking_id = uuid.UUID(str(order))
    except ValueError:
        return await answer(404, "unknown order")

    try:
        # one deadline for everything between the two log writes: the whole request stays < 30 s (rule 6)
        async with asyncio.timeout(svc.settings.webhook_budget_seconds):
            # 3. order unknown to booking-service -> 404
            try:
                if await svc.booking.get_booking(booking_id) is None:
                    return await answer(404, "unknown order")
            except UpstreamUnavailable:
                pass  # cannot check now; processing below is safe, confirm will be retried by the reconciler

            if status == PENDING:
                return await answer(200, "ignored: not a final status")

            # 4-5. FOR UPDATE on the payment and the state machine (shared with the reconciler)
            result = await handle_gateway_result(
                svc, booking_id=booking_id, external_payment_id=external_id, status=status
            )
    except TimeoutError:
        log.warning("webhook for order %s took too long; reconciler will finish it", booking_id)
        result = "timeout_deferred"
    except Exception:  # never a 5xx: the webhook is logged and the reconciler will finish the payment
        log.exception("webhook processing failed for order %s", booking_id)
        result = "error_deferred"

    # 6. 200 (all state changes are already committed)
    return await answer(200, result)
