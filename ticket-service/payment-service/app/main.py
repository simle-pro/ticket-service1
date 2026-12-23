"""payment-service entry point."""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from sqlalchemy import text

from app import __version__
from app.config import Settings, get_settings
from app import reconciler
from app.routes import internal, pay, wallet, webhooks
from app.services import Services

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(
    settings: Settings | None = None,
    *,
    gateway_transport: httpx.AsyncBaseTransport | None = None,
    booking_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = Services.build(
            settings, gateway_transport=gateway_transport, booking_transport=booking_transport
        )
        app.state.svc = svc
        app.state.engine = svc.engine
        stop = asyncio.Event()
        task = asyncio.create_task(reconciler.run_forever(svc, stop)) if settings.reconcile_enabled else None
        try:
            yield
        finally:
            stop.set()
            if task is not None:
                try:
                    await asyncio.wait_for(task, timeout=15)
                except (TimeoutError, asyncio.CancelledError):
                    task.cancel()
            await svc.aclose()

    app = FastAPI(title="payment-service", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.include_router(pay.router)
    app.include_router(webhooks.router)
    app.include_router(internal.router)
    app.include_router(wallet.router)

    @app.get("/health")
    async def health():
        try:
            async with app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            db = "ok"
        except Exception:
            db = "error"
        return {"status": "ok", "service": "payment-service", "version": __version__, "db": db}

    return app


app = create_app()
