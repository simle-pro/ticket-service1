"""Buying on behalf of a signed-in user. The public API of the TZ stays open for the autotest;
these routes add the account: who booked, and only the owner (or an admin) may see and pay."""

import asyncio
import logging
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.cancel import cancel_booking
from app.db import ADMIN, User, UserBooking
from app.deps import CurrentUser, Services, Svc, parse_uuid
from app.upstream import UpstreamDown, body_of

router = APIRouter(prefix="/api")
log = logging.getLogger("auth.bookings")


class SeatBody(BaseModel):
    seat_id: int = Field(strict=True)
    film_id: int = Field(default=1, strict=True, ge=1, le=4)


async def _check_owner(svc: Services, user: User, booking_id: uuid.UUID) -> int | None:
    async with svc.sm() as s:
        link = await s.get(UserBooking, booking_id)
    if user.role != ADMIN and (link is None or link.user_id != user.id):
        raise HTTPException(404, "Бронь не найдена")
    return link.film_id if link else None


@router.post("/bookings")
async def reserve(body: SeatBody, user: CurrentUser, svc: Svc) -> JSONResponse:
    resp = await svc.booking.request("POST", "/bookings", json=body.model_dump())
    data = body_of(resp)
    if resp.status_code == 201 and isinstance(data, dict) and "id" in data:
        data.setdefault("film_id", 1)
        try:
            async with svc.sm() as s, s.begin():
                s.add(UserBooking(
                    booking_id=uuid.UUID(str(data["id"])),
                    user_id=user.id,
                    seat_id=body.seat_id,
                    film_id=data["film_id"],
                ))
        except Exception:
            # the seat is held anyway; the user still gets the booking and can pay from this answer
            log.exception("could not save the owner of booking %s", data.get("id"))
    return JSONResponse(status_code=resp.status_code, content=data)


@router.get("/bookings/{booking_id}")
async def get_booking(booking_id: str, user: CurrentUser, svc: Svc) -> JSONResponse:
    bid = parse_uuid(booking_id)
    await _check_owner(svc, user, bid)
    resp = await svc.booking.request("GET", f"/bookings/{bid}")
    data = body_of(resp)
    if resp.status_code == 200 and isinstance(data, dict):
        data.setdefault("film_id", 1)
    return JSONResponse(status_code=resp.status_code, content=data)


@router.post("/bookings/{booking_id}/pay")
async def pay(booking_id: str, user: CurrentUser, svc: Svc) -> JSONResponse:
    bid = parse_uuid(booking_id)
    film_id = await _check_owner(svc, user, bid)
    resp = await svc.payment.request("POST", f"/bookings/{bid}/pay")
    data = body_of(resp)
    if resp.status_code == 202 and isinstance(data, dict) and film_id is not None:
        data["film_id"] = film_id
    return JSONResponse(status_code=resp.status_code, content=data)


@router.post("/bookings/{booking_id}/cancel")
async def cancel(booking_id: str, user: CurrentUser, svc: Svc) -> JSONResponse:
    """The owner: an unpaid hold at any time, a paid ticket within the cancel window (money back).
    An admin: any booking, no time limit."""
    bid = parse_uuid(booking_id)
    await _check_owner(svc, user, bid)
    window = None if user.role == ADMIN else svc.settings.cancel_window_seconds
    code, data = await cancel_booking(svc, bid, window)
    if code == 409:
        minutes = svc.settings.cancel_window_seconds // 60
        detail = (
            f"Билет можно вернуть только в течение {minutes} минут после оплаты"
            if data.get("reason") == "too_late"
            else "Эту бронь уже нельзя отменить"
        )
        return JSONResponse(status_code=409, content={"detail": detail, "reason": data.get("reason")})
    if code == 404:
        return JSONResponse(status_code=404, content={"detail": "Бронь не найдена"})
    return JSONResponse(status_code=code, content=data)


def _iso(value: object) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if hasattr(value, "isoformat") else None  # type: ignore[union-attr]


async def live_bookings(svc: Services, links: list[UserBooking]) -> list[dict]:
    """Current state of linked bookings with payment and cancel times; links to bookings deleted
    by a hall reset are removed."""
    sem = asyncio.Semaphore(10)
    token = {"X-Team-Token": svc.settings.team_token}

    async def one(link: UserBooking) -> dict | None:
        async with sem:
            resp = await svc.booking.request("GET", f"/internal/bookings/{link.booking_id}/details", headers=token)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise UpstreamDown("booking")
        d = body_of(resp)
        return {
            "id": d.get("id"),
            "seat_id": d.get("seat_id"),
            "film_id": d.get("film_id", link.film_id),
            "status": d.get("status"),
            "expires_at": d.get("expires_at"),
            "created_at": _iso(link.created_at),
            "paid_at": d.get("paid_at"),
            "cancelled_at": d.get("cancelled_at"),
            # was it paid before the cancel: then the money is (being) returned
            "refunded_payment": bool(d.get("refund_payment_id")),
        }

    results = await asyncio.gather(*(one(link) for link in links))
    gone = [link.booking_id for link, r in zip(links, results, strict=True) if r is None]
    if gone:
        async with svc.sm() as s, s.begin():
            await s.execute(delete(UserBooking).where(UserBooking.booking_id.in_(gone)))
    return [r for r in results if r is not None]


@router.get("/me/bookings")
async def my_bookings(user: CurrentUser, svc: Svc) -> dict:
    async with svc.sm() as s:
        links = list(
            await s.scalars(
                select(UserBooking).where(UserBooking.user_id == user.id).order_by(UserBooking.created_at.desc()).limit(100)
            )
        )
    return {"bookings": await live_bookings(svc, links), "cancel_window_seconds": svc.settings.cancel_window_seconds}
