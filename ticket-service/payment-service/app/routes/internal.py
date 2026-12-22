"""POST /internal/reset — only inside the docker network (the proxy never exposes /internal/*)."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import set_lock_timeout
from app.security import token_ok
from app.services import Services

router = APIRouter(prefix="/internal")
log = logging.getLogger("payment.internal")


@router.post("/reset")
async def reset(request: Request) -> JSONResponse:
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        return JSONResponse(status_code=401, content={"detail": "invalid token"})
    for attempt in range(3):
        try:
            async with svc.sm() as s, s.begin():
                # TRUNCATE needs an exclusive lock; never wait forever behind a payment being processed
                await set_lock_timeout(s, 5000)
                await s.execute(text("TRUNCATE payments, webhook_log, outgoing_log RESTART IDENTITY"))
            return JSONResponse(status_code=200, content={"status": "ok"})
        except DBAPIError:
            log.warning("reset attempt %s could not get the lock", attempt + 1)
    return JSONResponse(status_code=409, content={"detail": "busy, retry"})
