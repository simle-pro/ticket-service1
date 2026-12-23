import asyncio
import logging
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.booking_client import public_booking
from app.db import set_lock_timeout
from app.gateway import SUCCEEDED as GW_SUCCEEDED
from app.http import UpstreamUnavailable
from app.models import CREATING, FAILED, SUCCEEDED, Payment
from app.payflow import start_external_payment
from app.processing import advance
from app.security import token_ok
from app.services import Services
from app.timeutil import parse_utc, utcnow
from app.wallet import wallet_for_update

router = APIRouter()
log = logging.getLogger("payment.pay")


def _is_payable(booking: dict) -> bool:
    if booking.get("status") != "held":
        return False
    expires_at = parse_utc(booking.get("expires_at"))
    return expires_at is not None and expires_at > utcnow()


async def _verify_code(svc: Services, request: Request, booking_id: uuid.UUID) -> uuid.UUID | None:
    try:
        body = await request.json()
    except ValueError:
        body = None
    code = body.get("code") if isinstance(body, dict) else None
    if not isinstance(code, str) or len(code) != 10 or not code.isascii() or not code.isdigit():
        raise HTTPException(403, "Введите 10 цифр кода")
    wallet_id = None
    if svc.settings.demo_enabled:
        try:
            wallet_id = uuid.UUID(str(body.get("user_id")))
        except ValueError:
            raise HTTPException(403, "Демокарта не указана") from None
    status = await svc.booking.verify_code(booking_id, code)
    if status != 200:
        messages = {
            403: "Неверный код оплаты",
            404: "Бронь не найдена",
            409: "Бронь уже не действует",
            429: "Слишком много попыток. Попробуйте через 30 секунд",
        }
        raise HTTPException(status, messages[status])
    return wallet_id


async def _new_payment(
    svc: Services, booking_id: uuid.UUID, booking: dict, wallet_id: uuid.UUID | None
) -> Payment | None:
    async with svc.sm() as session, session.begin():
        await set_lock_timeout(session, svc.settings.lock_timeout_ms)
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:booking, 9411))"),
            {"booking": str(booking_id)},
        )
        existing = await session.scalar(
            select(Payment.id).where(Payment.booking_id == booking_id, Payment.status != FAILED).limit(1)
        )
        if existing is not None:
            return None
        demo = svc.settings.demo_enabled
        amount = svc.settings.payment_amount
        if demo:
            if wallet_id is None:
                raise HTTPException(403, "Подтвердите оплату на странице брони")
            # This debit and the durable payment row commit together. A failed
            # confirmation is compensated by the same refund path as a cancellation.
            wallet = await wallet_for_update(session, wallet_id)
            if wallet.balance < amount:
                raise HTTPException(402, "Недостаточно средств. Пополните демокарту")
            wallet.balance -= amount
        if not _is_payable(booking):
            raise HTTPException(409, "Время брони истекло")
        payment_id = uuid.uuid4()
        payment = Payment(
            id=payment_id,
            booking_id=booking_id,
            status=SUCCEEDED if demo else CREATING,
            external_payment_id=f"demo-{payment_id}" if demo else None,
            is_demo=demo,
            wallet_id=wallet_id,
            amount=amount,
        )
        session.add(payment)
    return payment


@router.post("/bookings/{booking_id}/pay", status_code=202)
async def pay(booking_id: str, request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    try:
        bid = uuid.UUID(booking_id)
    except ValueError:
        raise HTTPException(404, "booking not found") from None

    trusted = token_ok(svc.settings.team_token, request.headers.get("x-team-token"))
    if svc.settings.demo_enabled and not trusted:
        raise HTTPException(401, "Подтвердите оплату на странице брони")

    loop = asyncio.get_running_loop()
    deadline = loop.time() + svc.settings.pay_budget_seconds
    try:
        async with asyncio.timeout_at(deadline):
            booking = await svc.booking.get_booking(bid)
            if booking is None:
                raise HTTPException(404, "booking not found")
            if not _is_payable(booking):
                return JSONResponse(
                    status_code=409, content={"detail": "booking is not held", "booking": public_booking(booking)}
                )
            wallet_id = None
            if booking.get("requires_code"):
                if not trusted:
                    raise HTTPException(401, "Подтвердите оплату на странице брони")
                wallet_id = await _verify_code(svc, request, bid)
            elif svc.settings.demo_enabled:
                raise HTTPException(403, "Для оплаты нужна бронь с кодом")
            if not svc.settings.payment_url.strip() and not svc.settings.demo_enabled:
                raise HTTPException(409, "Онлайн-оплата недоступна")
            payment = await _new_payment(svc, bid, booking, wallet_id)
    except UpstreamUnavailable:
        raise HTTPException(409, "booking service unavailable, retry later") from None
    except (TimeoutError, SQLAlchemyError):
        raise HTTPException(409, "payment service busy, retry later") from None

    if payment is not None:
        budget = min(svc.settings.pay_external_budget_seconds, max(deadline - loop.time(), 0.1))
        try:
            async with asyncio.timeout(budget):
                if payment.is_demo:
                    await advance(svc, payment.id, GW_SUCCEEDED)
                else:
                    await start_external_payment(svc, payment.id, bid)
        except Exception:
            log.exception("payment for booking %s deferred to reconciler", bid)
    return JSONResponse(status_code=202, content=public_booking(booking))
