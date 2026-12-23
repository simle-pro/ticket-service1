"""Everything a request handler or the reconciler needs, created once per process."""

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import make_engine, make_log_engine, make_sessionmaker
from app.booking_client import BookingClient
from app.outlog import BatchLogWriter
from app.gateway import GatewayClient


@dataclass
class Services:
    settings: Settings
    engine: AsyncEngine
    sm: async_sessionmaker[AsyncSession]
    log_engine: AsyncEngine
    log_sm: async_sessionmaker[AsyncSession]
    gateway: GatewayClient
    booking: BookingClient

    @classmethod
    def build(
        cls,
        settings: Settings,
        *,
        gateway_transport: httpx.AsyncBaseTransport | None = None,
        booking_transport: httpx.AsyncBaseTransport | None = None,
    ) -> "Services":
        engine = make_engine(settings)
        sm = make_sessionmaker(engine)
        log_engine = make_log_engine(settings)
        log_sm = make_sessionmaker(log_engine)
        gateway = GatewayClient(
            "" if settings.demo_enabled else settings.payment_url,
            settings.team_token,
            settings.http_timeout_seconds,
            log_sm,
            transport=gateway_transport,
            amount=settings.payment_amount,
        )
        booking = BookingClient(
            settings.booking_service_url,
            settings.team_token,
            settings.http_timeout_seconds,
            log_sm,
            transport=booking_transport,
            batch_log=BatchLogWriter(log_sm),
        )
        return cls(
            settings=settings, engine=engine, sm=sm, log_engine=log_engine, log_sm=log_sm, gateway=gateway, booking=booking
        )

    async def aclose(self) -> None:
        await self.gateway.aclose()
        await self.booking.aclose()
        await self.booking._batch_log.aclose()
        await self.engine.dispose()
        await self.log_engine.dispose()
