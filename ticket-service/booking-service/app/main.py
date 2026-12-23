import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import asyncpg
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import protected, public
from app.application.errors import NotFound, PaymentResetFailed, SeatBusy
from app.application.service import BookingService
from app.config import Settings
from app.infrastructure.payment import HttpPayments
from app.infrastructure.postgres import PostgresTransactions, initialize

logger = logging.getLogger(__name__)


async def sweep(service: BookingService) -> None:
    while True:
        try:
            await service.release_due()
        except Exception:
            logger.exception("Failed to release overdue seats. Retrying on the next tick.")
        await asyncio.sleep(1)


def create_app(
    settings: Settings | None = None, *, payment_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings or Settings()
        token = config.team_token.get_secret_value()
        async with (
            asyncpg.create_pool(
                config.dsn,
                min_size=2,
                max_size=32,
                command_timeout=12,
                server_settings={"timezone": "UTC"},
            ) as pool,
            asyncpg.create_pool(
                config.dsn,
                min_size=0,
                max_size=9,  # one coordinator, up to eight competing DB transactions
                command_timeout=5,
                max_inactive_connection_lifetime=30,
                server_settings={"timezone": "UTC", "search_path": "booking_race"},
            ) as race_pool,
            httpx.AsyncClient(
                base_url=str(config.payment_service_url),
                headers={"X-Team-Token": token},
                timeout=5,
                transport=payment_transport,
                trust_env=False,
            ) as client,
        ):
            await initialize(pool, config.hold_seconds)
            service = BookingService(
                PostgresTransactions(pool), HttpPayments(client), config.ticket_seconds
            )
            app.state.service = service
            app.state.team_token = token.encode()
            app.state.pool = pool
            app.state.race_pool = race_pool
            worker = asyncio.create_task(sweep(service), name="release-due-seats")
            try:
                yield
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker

    app = FastAPI(title="Booking service", version="1.0.0", lifespan=lifespan)
    app.include_router(public)
    app.include_router(protected)

    @app.exception_handler(NotFound)
    async def missing(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(SeatBusy)
    async def conflict(_: Request, exc: SeatBusy) -> JSONResponse:
        return JSONResponse({"detail": "Seat already occupied"}, status_code=409)

    @app.exception_handler(PaymentResetFailed)
    async def reset_failed(_: Request, exc: PaymentResetFailed) -> JSONResponse:
        return JSONResponse(
            {"detail": "Hall reset, payment reset unconfirmed. Retry reset."}, status_code=409
        )

    return app


app = create_app()
