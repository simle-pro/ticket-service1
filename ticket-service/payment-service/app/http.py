"""Base HTTP client: timeout on every request, every request written to outgoing_log."""

import asyncio
import time
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import outlog


class UpstreamUnavailable(Exception):
    """No usable answer: timeout, connection error or 5xx. The real state is unknown."""


class LoggedClient:
    target: str = ""

    def __init__(
        self,
        base_url: str,
        token: str,
        timeout: float,
        sessionmaker: async_sessionmaker[AsyncSession],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.total_timeout = timeout * 2  # httpx timeouts are per phase; this one limits the whole request
        self._sm = sessionmaker
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"X-Team-Token": token},
            timeout=httpx.Timeout(timeout),
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> httpx.Response:
        """Send a request. Returns the response for any status < 500, raises UpstreamUnavailable otherwise."""
        url = self.base_url + path
        if params:
            url += "?" + str(httpx.QueryParams(params))
        row_id = await outlog.outgoing_start(self._sm, self.target, method, url, json)
        started = time.monotonic()
        try:
            async with asyncio.timeout(self.total_timeout):
                resp = await self._client.request(method, path, json=json, params=params)
        except (httpx.HTTPError, OSError, TimeoutError) as exc:  # timeouts, refused connections, protocol errors
            await outlog.outgoing_finish(
                self._sm,
                row_id,
                status=None,
                response_body=None,
                error=f"{type(exc).__name__}: {exc}"[:1000],
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            raise UpstreamUnavailable(f"{method} {url}: {type(exc).__name__}") from exc
        await outlog.outgoing_finish(
            self._sm,
            row_id,
            status=resp.status_code,
            response_body=resp.text,
            error=None,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        if resp.status_code >= 500:
            raise UpstreamUnavailable(f"{method} {url}: HTTP {resp.status_code}")
        return resp


def json_or_none(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None
