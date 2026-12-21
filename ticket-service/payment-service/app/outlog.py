"""Writing outgoing_log / webhook_log rows.

Log rows are written in their own short transactions so they survive a rollback of the business
transaction. A failure to write a log row is reported to stderr but never breaks the request.
"""

import asyncio
import json
import logging
from typing import Any

from sqlalchemy import func, insert, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import OutgoingLog, WebhookLog

log = logging.getLogger("payment.outlog")

MAX_BODY = 10_000
LOG_WRITE_TIMEOUT = 3.0  # a log write must never make a request slow
HIDDEN_HEADERS = {"x-team-token", "authorization", "cookie", "proxy-authorization"}


def to_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return value[:MAX_BODY]


async def outgoing_start(
    sm: async_sessionmaker[AsyncSession], target: str, method: str, url: str, body: Any
) -> int | None:
    try:
        async with asyncio.timeout(LOG_WRITE_TIMEOUT), sm() as s:
            row_id = await s.scalar(
                insert(OutgoingLog)
                .values(target=target, method=method, url=url, request_body=to_text(body))
                .returning(OutgoingLog.id)
            )
            await s.commit()
            return row_id
    except Exception:
        log.exception("outgoing_log insert failed")
        return None


async def outgoing_finish(
    sm: async_sessionmaker[AsyncSession],
    row_id: int | None,
    *,
    status: int | None,
    response_body: Any,
    error: str | None,
    duration_ms: int,
) -> None:
    if row_id is None:
        return
    try:
        async with asyncio.timeout(LOG_WRITE_TIMEOUT), sm() as s:
            await s.execute(
                update(OutgoingLog)
                .where(OutgoingLog.id == row_id)
                .values(
                    response_status=status,
                    response_body=to_text(response_body),
                    error=error,
                    duration_ms=duration_ms,
                    finished_at=func.now(),
                )
            )
            await s.commit()
    except Exception:
        log.exception("outgoing_log update failed")


async def webhook_received(
    sm: async_sessionmaker[AsyncSession], *, headers: dict[str, str], body: bytes, remote_addr: str | None
) -> int | None:
    safe_headers = {k: v for k, v in headers.items() if k.lower() not in HIDDEN_HEADERS}
    try:
        async with asyncio.timeout(LOG_WRITE_TIMEOUT), sm() as s:
            row_id = await s.scalar(
                insert(WebhookLog)
                .values(
                    headers=safe_headers,
                    body=body.decode("utf-8", errors="replace"),
                    remote_addr=remote_addr,
                )
                .returning(WebhookLog.id)
            )
            await s.commit()
            return row_id
    except Exception:
        log.exception("webhook_log insert failed")
        return None


async def webhook_finished(
    sm: async_sessionmaker[AsyncSession], row_id: int | None, *, token_ok: bool, status: int, result: str
) -> None:
    if row_id is None:
        return
    try:
        async with asyncio.timeout(LOG_WRITE_TIMEOUT), sm() as s:
            await s.execute(
                update(WebhookLog)
                .where(WebhookLog.id == row_id)
                .values(token_ok=token_ok, response_status=status, result=result[:MAX_BODY], processed_at=func.now())
            )
            await s.commit()
    except Exception:
        log.exception("webhook_log update failed")
