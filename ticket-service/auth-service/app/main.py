import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app import __version__
from app.cancel import retry_forever
from app.checkout import router as checkout_router
from app.config import Settings
from app.db import ADMIN, User, init_schema, make_engine, make_sessionmaker
from app.deps import Services
from app.routes_admin import router as admin_router
from app.routes_auth import router as auth_router
from app.routes_bookings import router as bookings_router
from app.security import LoginLimiter, hash_password
from app.upstream import Upstream, UpstreamDown

log = logging.getLogger("auth")


async def ensure_admin(svc: Services) -> None:
    name, password = svc.settings.admin_username.strip(), svc.settings.admin_password
    if not name or not password:
        log.warning("ADMIN_USERNAME / ADMIN_PASSWORD are not set: no admin is created")
        return
    async with svc.sm() as s, s.begin():
        await s.execute(text("SELECT pg_advisory_xact_lock(71003)"))
        user = await s.scalar(select(User).where(User.username_key == name.lower()))
        if user is None:
            s.add(User(username=name, username_key=name.lower(), password_hash=await hash_password(password), role=ADMIN))
        else:
            user.role, user.blocked = ADMIN, False


def create_app(
    settings: Settings | None = None,
    booking_transport: httpx.AsyncBaseTransport | None = None,
    payment_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg = settings or Settings()  # type: ignore[call-arg]  # values come from the environment
        engine = make_engine(cfg.auth_database_url, cfg.db_pool_size, cfg.db_max_overflow)
        booking = httpx.AsyncClient(base_url=cfg.booking_service_url, timeout=cfg.booking_timeout_seconds, transport=booking_transport, trust_env=False)
        payment = httpx.AsyncClient(base_url=cfg.payment_service_url, timeout=cfg.payment_timeout_seconds, transport=payment_transport, trust_env=False)
        svc = Services(
            settings=cfg,
            engine=engine,
            sm=make_sessionmaker(engine),
            booking=Upstream("booking", booking),
            payment=Upstream("payment", payment),
            limiter=LoginLimiter(),
            clients=[booking, payment],
        )
        await init_schema(engine)
        await ensure_admin(svc)
        app.state.svc = svc
        stop = asyncio.Event()
        retry = asyncio.create_task(retry_forever(svc, stop))
        try:
            yield
        finally:
            stop.set()
            await retry
            for c in svc.clients:
                await c.aclose()
            await engine.dispose()

    app = FastAPI(title="auth-service", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(auth_router)
    app.include_router(checkout_router)
    app.include_router(bookings_router)
    app.include_router(admin_router)

    @app.exception_handler(UpstreamDown)
    async def upstream_down(_: Request, exc: UpstreamDown) -> JSONResponse:
        name = "сервис зала" if exc.service == "booking" else "сервис платежей"
        return JSONResponse(status_code=503, content={"detail": f"{name.capitalize()} сейчас недоступен, попробуйте через несколько секунд"})

    @app.get("/health", include_in_schema=False)
    async def health(request: Request) -> dict:
        async with request.app.state.svc.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": __version__}

    return app


app = create_app()
