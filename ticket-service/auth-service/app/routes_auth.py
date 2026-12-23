import secrets

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import BUYER, GUEST, User
from app.deps import CurrentUser, Svc, public_user
from app.security import DUMMY_HASH, hash_password, make_token, verify_password

router = APIRouter(prefix="/api/auth")

USERNAME = r"^[A-Za-z0-9_.-]+$"


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME)
    password: str = Field(min_length=8, max_length=128)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


def _session(svc, user: User) -> dict:
    return {"token": make_token(user.id, svc.settings.auth_secret, svc.settings.token_ttl_hours), "user": public_user(user)}


@router.post("/guest", status_code=201)
async def guest(svc: Svc) -> dict:
    # The prefix is outside the alphabet accepted for registered accounts.
    name = "Гость-" + secrets.token_hex(10)
    user = User(username=name, username_key=name.lower(), password_hash=GUEST, role=BUYER)
    async with svc.sm() as s, s.begin():
        s.add(user)
    return {"token": make_token(user.id, svc.settings.auth_secret, 24 * 180), "user": public_user(user)}


@router.post("/register", status_code=201)
async def register(body: Credentials, svc: Svc) -> dict:
    user = User(username=body.username, username_key=body.username.lower(), password_hash=await hash_password(body.password), role=BUYER)
    try:
        async with svc.sm() as s, s.begin():
            s.add(user)
    except IntegrityError:
        raise HTTPException(409, "Такой логин уже занят") from None
    return _session(svc, user)


@router.post("/login")
async def login(body: LoginBody, svc: Svc) -> dict:
    key = body.username.lower()
    if svc.limiter.blocked(key):
        raise HTTPException(429, "Слишком много попыток. Подождите минуту.")
    async with svc.sm() as s:
        user = await s.scalar(select(User).where(User.username_key == key))
    ok = await verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        svc.limiter.fail(key)
        raise HTTPException(401, "Неверный логин или пароль")
    svc.limiter.success(key)
    if user.blocked:
        raise HTTPException(403, "Аккаунт заблокирован администратором")
    return _session(svc, user)


@router.get("/me")
async def me(user: CurrentUser) -> dict:
    return public_user(user)


class PasswordBody(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/password")
async def change_password(body: PasswordBody, user: CurrentUser, svc: Svc) -> dict:
    key = user.username_key
    if svc.limiter.blocked(key):
        raise HTTPException(429, "Слишком много попыток. Подождите минуту.")
    if not await verify_password(body.old_password, user.password_hash):
        svc.limiter.fail(key)
        raise HTTPException(400, "Текущий пароль указан неверно")
    new_hash = await hash_password(body.new_password)
    async with svc.sm() as s, s.begin():
        row = await s.get(User, user.id, with_for_update=True)
        if row is not None:
            row.password_hash = new_hash
    return {"status": "ok"}
