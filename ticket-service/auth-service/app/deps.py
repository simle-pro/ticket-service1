import uuid
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.config import Settings
from app.db import ADMIN, GUEST, User
from app.security import LoginLimiter, read_token
from app.upstream import Upstream


@dataclass
class Services:
    settings: Settings
    engine: AsyncEngine
    sm: async_sessionmaker
    booking: Upstream
    payment: Upstream
    limiter: LoginLimiter
    clients: list[httpx.AsyncClient]


def get_svc(request: Request) -> Services:
    return request.app.state.svc


Svc = Annotated[Services, Depends(get_svc)]


async def current_user(request: Request, svc: Svc) -> User:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    user_id = read_token(token, svc.settings.auth_secret) if scheme.lower() == "bearer" and token else None
    if user_id is None:
        raise HTTPException(401, "Войдите в аккаунт")
    async with svc.sm() as s:
        user = await s.get(User, user_id)
    if user is None:
        raise HTTPException(401, "Аккаунт не найден, войдите снова")
    if user.blocked:
        raise HTTPException(403, "Аккаунт заблокирован администратором")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def admin_user(user: CurrentUser) -> User:
    if user.role != ADMIN:
        raise HTTPException(403, "Нужны права администратора")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


def parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(404, "Бронь не найдена") from None


def public_user(u: User) -> dict:
    return {
        "id": str(u.id),
        "username": u.username,
        "role": u.role,
        "guest": u.password_hash == GUEST,
        "blocked": u.blocked,
        "created_at": u.created_at.isoformat().replace("+00:00", "Z") if u.created_at else None,
    }
