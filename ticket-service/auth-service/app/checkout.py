"""One-time browser handoff. Neither the buyer token nor the payment code leaves the catalogue."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, update

from app.db import CheckoutGrant, User, UserBooking
from app.deps import CurrentUser, Svc, current_user, parse_uuid, public_user
from app.upstream import body_of

router = APIRouter(prefix="/api")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/bookings/{booking_id}/handoff")
async def handoff(booking_id: str, user: CurrentUser, svc: Svc) -> dict:
    bid = parse_uuid(booking_id)
    ticket = secrets.token_urlsafe(32)
    async with svc.sm() as s, s.begin():
        link = await s.get(UserBooking, bid)
        if not link or link.user_id != user.id:
            raise HTTPException(404, "Бронь не найдена")
        await s.execute(delete(CheckoutGrant).where(CheckoutGrant.expires_at <= func.now()))
        s.add(CheckoutGrant(
            digest=_digest(ticket), booking_id=bid, redeemed=False,
            expires_at=datetime.now(UTC) + timedelta(seconds=90),
        ))
    return {"ticket": ticket}


class ExchangeBody(BaseModel):
    ticket: str = Field(min_length=1, max_length=128, repr=False)


@router.post("/auth/exchange")
async def exchange(body: ExchangeBody, svc: Svc) -> dict:
    token = "checkout_" + secrets.token_urlsafe(32)
    async with svc.sm() as s, s.begin():
        # Replace the digest atomically: even simultaneous redemptions cannot reuse the ticket.
        bid = await s.scalar(
            update(CheckoutGrant)
            .where(CheckoutGrant.digest == _digest(body.ticket), CheckoutGrant.redeemed.is_(False),
                   CheckoutGrant.expires_at > func.now())
            .values(digest=_digest(token), redeemed=True, expires_at=datetime.now(UTC) + timedelta(minutes=30))
            .returning(CheckoutGrant.booking_id)
        )
        link = await s.get(UserBooking, bid) if bid else None
        user = await s.get(User, link.user_id) if link else None
        if not user or user.blocked:
            raise HTTPException(401, "Ссылка недействительна. Откройте оплату заново из брони")
    return {"token": token, "user": public_user(user), "bookingId": str(bid)}


async def buyer(request: Request, svc: Svc) -> User:
    """Only booking detail, payment and wallet routes opt into scoped checkout sessions."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    request.state.checkout = False
    if scheme.lower() != "bearer" or not token.startswith("checkout_"):
        if request.url.hostname == "student8.softclub.tj":
            raise HTTPException(401, "Перейдите к оплате из брони")
        return await current_user(request, svc)
    async with svc.sm() as s:
        grant = await s.get(CheckoutGrant, _digest(token))
        if not grant or not grant.redeemed or grant.expires_at <= datetime.now(UTC):
            raise HTTPException(401, "Сеанс оплаты истёк. Откройте оплату из брони")
        param = request.path_params.get("booking_id")
        if param is not None and parse_uuid(param) != grant.booking_id:
            raise HTTPException(404, "Бронь не найдена")
        link = await s.get(UserBooking, grant.booking_id)
        user = await s.get(User, link.user_id) if link else None
        if not user or user.blocked:
            raise HTTPException(403, "Доступ заблокирован")
    request.state.checkout = True
    return user


Buyer = Annotated[User, Depends(buyer)]


class TopUp(BaseModel):
    amount: int = Field(strict=True, ge=1, le=10_000)
    request_id: uuid.UUID


@router.get("/wallet")
async def wallet(user: Buyer, svc: Svc) -> JSONResponse:
    r = await svc.payment.request("GET", f"/internal/wallets/{user.id}", headers={"X-Team-Token": svc.settings.team_token})
    return JSONResponse(status_code=r.status_code, content=body_of(r))


@router.post("/wallet/top-up")
async def top_up(body: TopUp, user: Buyer, svc: Svc) -> JSONResponse:
    r = await svc.payment.request("POST", f"/internal/wallets/{user.id}/top-up",
                                  headers={"X-Team-Token": svc.settings.team_token}, json=body.model_dump(mode="json"))
    return JSONResponse(status_code=r.status_code, content=body_of(r))


@router.post("/race")
async def race(_: CurrentUser, svc: Svc) -> JSONResponse:
    r = await svc.booking.request("POST", "/internal/race", headers={"X-Team-Token": svc.settings.team_token}, timeout=15)
    return JSONResponse(status_code=r.status_code, content=body_of(r))
