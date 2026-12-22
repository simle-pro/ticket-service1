"""Create a superuser (admin), or make an existing user an admin.

    docker compose exec auth-service python -m app.createsuperuser
    docker compose exec auth-service python -m app.createsuperuser --username boss
    docker compose exec auth-service python -m app.createsuperuser --username boss --set-password
    printf '%s' 'long-password' | docker compose exec -T auth-service \
        python -m app.createsuperuser --username boss --password-stdin

A new user always needs a password. An existing user becomes an admin and is unblocked;
the password is changed only with --set-password (or --password-stdin).
"""

import argparse
import asyncio
import getpass
import re
import sys
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.db import ADMIN, User, init_schema, make_engine, make_sessionmaker
from app.security import hash_password

USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD = 8


class InputError(Exception):
    pass


@dataclass
class Result:
    created: bool
    promoted: bool
    password_changed: bool


def check_username(name: str) -> str:
    name = name.strip()
    if not USERNAME.match(name):
        raise InputError("Логин: от 3 до 32 символов, латинские буквы, цифры, точка, дефис, подчёркивание.")
    return name


def check_password(password: str) -> str:
    if not MIN_PASSWORD <= len(password) <= 128:
        raise InputError(f"Пароль: от {MIN_PASSWORD} до 128 символов.")
    return password


async def find(sm: async_sessionmaker, username: str) -> User | None:
    async with sm() as s:
        return await s.scalar(select(User).where(User.username_key == username.lower()))


async def create_superuser(sm: async_sessionmaker, username: str, password: str | None) -> Result:
    """password=None keeps the password of an existing user."""
    username = check_username(username)
    new_hash = await hash_password(check_password(password)) if password is not None else None
    async with sm() as s, s.begin():
        user = await s.scalar(select(User).where(User.username_key == username.lower()).with_for_update())
        if user is None:
            if new_hash is None:
                raise InputError("Для нового пользователя нужен пароль.")
            s.add(User(username=username, username_key=username.lower(), password_hash=new_hash, role=ADMIN))
            return Result(created=True, promoted=False, password_changed=True)
        promoted = user.role != ADMIN or user.blocked
        user.role, user.blocked = ADMIN, False
        if new_hash is not None:
            user.password_hash = new_hash
        return Result(created=False, promoted=promoted, password_changed=new_hash is not None)


def ask_password() -> str:
    for _ in range(3):
        first = getpass.getpass("Пароль: ")
        try:
            check_password(first)
        except InputError as exc:
            print(exc, file=sys.stderr)
            continue
        if getpass.getpass("Пароль ещё раз: ") == first:
            return first
        print("Пароли не совпали.", file=sys.stderr)
    raise InputError("Пароль не задан.")


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.createsuperuser", description="Создать администратора")
    parser.add_argument("--username", help="логин (если не указан, спросим)")
    parser.add_argument("--set-password", action="store_true", help="сменить пароль, если пользователь уже есть")
    parser.add_argument("--password-stdin", action="store_true", help="прочитать пароль из stdin (для скриптов)")
    args = parser.parse_args(argv)

    settings = Settings()  # type: ignore[call-arg]  # values come from the environment
    engine = make_engine(settings.auth_database_url, pool_size=1, max_overflow=0)
    try:
        await init_schema(engine)
        sm = make_sessionmaker(engine)
        username = check_username(args.username if args.username else input("Логин: "))
        exists = await find(sm, username) is not None
        password: str | None = None
        if args.password_stdin:
            password = sys.stdin.read().rstrip("\r\n")
        elif not exists or args.set_password:
            password = ask_password()
        result = await create_superuser(sm, username, password)
    except InputError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print("\nОтменено.", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()

    if result.created:
        print(f"Готово: администратор {username} создан.")
    else:
        what = "назначен администратором" if result.promoted else "уже администратор"
        extra = ", пароль изменён" if result.password_changed else ""
        print(f"Готово: {username} {what}{extra}.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
