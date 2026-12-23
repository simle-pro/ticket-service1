"""Base HTTP client: timeout on every request, every request written to outgoing_log."""

import asyncio
import time
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import outlog
from app.timeutil import utcnow


class UpstreamUnavailable(Exception):
    """No usable answer: timeout, connection error or 5xx. The real state is unknown."""


class LoggedClient:
    target: str = ""
    # True: a row is written BEFORE the request and completed after it (a crash mid-request still leaves a trace).
    # False: one complete row is queued after the request and written in batches (does not slow the request down).
    log_before_request: bool = True

    def __init__(
        self,
        base_url: str,
        token: str,
        timeout: float,
        sessionmaker: async_sessionmaker[AsyncSession],
        transport: httpx.AsyncBaseTransport | None = None,
        batch_log: "outlog.BatchLogWriter | None" = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.total_timeout = timeout * 2  # httpx timeouts are per phase; this one limits the whole request
        self._sm = sessionmaker
        self._batch_log = batch_log or outlog.BatchLogWriter(sessionmaker)
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"X-Team-Token": token},
            timeout=httpx.Timeout(timeout),
            limits=httpx.Limits(max_connections=1000, max_keepalive_connections=100),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._batch_log.flush()
        await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        sensitive: bool = False,
    ) -> httpx.Response:
        """Send a request. Returns the response for any status < 500, raises UpstreamUnavailable otherwise."""
        url = self.base_url + path
        if params:
            url += "?" + str(httpx.QueryParams(params))
        logged_body = None if sensitive else json
        row_id = None
        if self.log_before_request:
            row_id = await outlog.outgoing_start(self._sm, self.target, method, url, logged_body)
        started_at, started = utcnow(), time.monotonic()
        resp: httpx.Response | None = None
        error: str | None = None
        try:
            async with asyncio.timeout(self.total_timeout):
                resp = await self._client.request(method, path, json=json, params=params)
        except (httpx.HTTPError, OSError, TimeoutError) as exc:  # timeouts, refused connections, protocol errors
            error = type(exc).__name__ if sensitive else f"{type(exc).__name__}: {exc}"[:1000]
        duration_ms = int((time.monotonic() - started) * 1000)
        status = resp.status_code if resp is not None else None
        body = resp.text if resp is not None and not sensitive else None
        if self.log_before_request:
            await outlog.outgoing_finish(
                self._sm, row_id, status=status, response_body=body, error=error, duration_ms=duration_ms
            )
        else:
            self._batch_log.put(
                outlog.outgoing_row(
                    target=self.target, method=method, url=url, body=logged_body, started_at=started_at,
                    status=status, response_body=body, error=error, duration_ms=duration_ms, finished_at=utcnow(),
                )
            )
        if resp is None:
            raise UpstreamUnavailable(f"{method} {url}: {error}")
        if resp.status_code >= 500:
            raise UpstreamUnavailable(f"{method} {url}: HTTP {resp.status_code}")
        return resp


def json_or_none(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None
