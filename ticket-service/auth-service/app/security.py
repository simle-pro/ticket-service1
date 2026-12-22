import asyncio
import base64
import hashlib
import hmac
import os
import time
import uuid
from collections import defaultdict, deque

import jwt

_N, _R, _P = 2**14, 8, 1  # scrypt cost: ~50 ms per hash


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


async def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = await asyncio.to_thread(_scrypt, password, salt, _N, _R, _P)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


async def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        got = await asyncio.to_thread(_scrypt, password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except ValueError:
        return False


# A stored hash for a password nobody knows: checked when the username does not exist,
# so a wrong username takes as long as a wrong password.
DUMMY_HASH = f"scrypt${_N}${_R}${_P}${_b64(b'0' * 16)}${_b64(b'0' * 32)}"


def make_token(user_id: uuid.UUID, secret: str, ttl_hours: int) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + ttl_hours * 3600}, secret, algorithm="HS256")


def read_token(token: str, secret: str) -> uuid.UUID | None:
    try:
        data = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "exp"]})
        return uuid.UUID(data["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


class LoginLimiter:
    """At most `limit` failed logins per username per `window` seconds (in memory, per worker)."""

    def __init__(self, limit: int = 5, window: float = 60) -> None:
        self.limit, self.window = limit, window
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, key: str) -> deque[float]:
        q = self._fails[key]
        now = time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.limit

    def fail(self, key: str) -> None:
        self._recent(key).append(time.monotonic())
        if len(self._fails) > 10_000:  # never grow without bound
            self._fails.clear()

    def success(self, key: str) -> None:
        self._fails.pop(key, None)
