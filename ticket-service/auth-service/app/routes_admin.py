import uuid

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.db import ADMIN, GUEST, CancelJob, User, UserBooking
from app.deps import AdminUser, Services, Svc, public_user
from app.upstream import body_of

router = APIRouter(prefix="/api/admin")


def _token(svc: Services) -> dict[str, str]:
    return {"X-Team-Token": svc.settings.team_token}


async def _owners(svc: Services, booking_ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[str, int, int]]:
    if not booking_ids:
        return {}
    async with svc.sm() as s:
        rows = await s.execute(
            select(UserBooking.booking_id, User.username, UserBooking.seat_id, UserBooking.film_id)
            .join(User, User.id == UserBooking.user_id)
            .where(UserBooking.booking_id.in_(booking_ids))
        )
    return {bid: (name, seat, film) for bid, name, seat, film in rows}


def _uuid_or_none(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@router.get("/overview")
async def overview(_: AdminUser, svc: Svc, film_id: int = Query(1, ge=1, le=4)) -> dict:
    seats = await svc.booking.json("GET", "/seats", params={"film_id": film_id})
    async with svc.sm() as s:
        users = await s.scalar(select(func.count()).select_from(User))
        admins = await s.scalar(select(func.count()).select_from(User).where(User.role == ADMIN))
    count = lambda st: sum(1 for x in seats if x.get("status") == st)
    return {
        "film_id": film_id,
        "seats": {"total": len(seats), "free": count("free"), "held": count("held"), "sold": count("sold")},
        "users": {"total": users, "admins": admins},
    }


@router.get("/bookings")
async def all_bookings(_: AdminUser, svc: Svc, limit: int = Query(200, ge=1, le=1000)) -> dict:
    items = await svc.booking.json("GET", "/internal/bookings", params={"limit": limit}, headers=_token(svc))
    owners = await _owners(svc, {b for i in items if (b := _uuid_or_none(i.get("id")))})
    for i in items:
        owner = owners.get(_uuid_or_none(i.get("id")))  # type: ignore[arg-type]
        i["username"] = owner[0] if owner else None
        i.setdefault("film_id", 1)
    return {"bookings": items}


@router.get("/payments")
async def all_payments(_: AdminUser, svc: Svc, limit: int = Query(200, ge=1, le=1000)) -> dict:
    data = await svc.payment.json("GET", "/internal/payments", params={"limit": limit}, headers=_token(svc))
    items = data.get("payments", []) if isinstance(data, dict) else []
    owners = await _owners(svc, {b for i in items if (b := _uuid_or_none(i.get("booking_id")))})
    for i in items:
        owner = owners.get(_uuid_or_none(i.get("booking_id")))  # type: ignore[arg-type]
        i["username"], i["seat_id"], i["film_id"] = owner if owner else (None, None, None)
    return {"payments": items}


@router.get("/users")
async def users(_: AdminUser, svc: Svc) -> dict:
    async with svc.sm() as s:
        counts = (
            select(UserBooking.user_id, func.count().label("n")).group_by(UserBooking.user_id).subquery()
        )
        rows = await s.execute(
            select(User, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.user_id == User.id)
            .order_by(User.created_at)
        )
        return {"users": [{**public_user(u), "bookings": n} for u, n in rows]}


class UserPatch(BaseModel):
    role: str | None = Field(default=None, pattern="^(buyer|admin)$")
    blocked: bool | None = None


@router.patch("/users/{user_id}")
async def change_user(user_id: str, body: UserPatch, admin: AdminUser, svc: Svc) -> dict:
    uid = _uuid_or_none(user_id)
    if uid is None:
        raise HTTPException(404, "Пользователь не найден")
    if uid == admin.id:
        # an admin can never lock themselves out, so there is always at least one admin
        raise HTTPException(400, "Свою роль и доступ менять нельзя")
    async with svc.sm() as s, s.begin():
        user = await s.get(User, uid, with_for_update=True)
        if user is None:
            raise HTTPException(404, "Пользователь не найден")
        if user.password_hash == GUEST and body.role == ADMIN:
            raise HTTPException(400, "Гостевой профиль нельзя назначить администратором")
        if body.role is not None:
            user.role = body.role
        if body.blocked is not None:
            user.blocked = body.blocked
    return public_user(user)


class ResetBody(BaseModel):
    seats: int = Field(strict=True, gt=0, le=2_147_483_647)
    hold_seconds: int = Field(strict=True, gt=0, le=2_147_483_647)


@router.post("/reset")
async def reset(body: ResetBody, _: AdminUser, svc: Svc) -> JSONResponse:
    """Same as POST /test/reset, but the team token stays on the server."""
    resp = await svc.booking.request("POST", "/test/reset", json=body.model_dump(), headers=_token(svc))
    if resp.status_code == 200:
        async with svc.sm() as s, s.begin():
            await s.execute(delete(UserBooking))
            await s.execute(delete(CancelJob))
    return JSONResponse(status_code=resp.status_code, content=body_of(resp))


