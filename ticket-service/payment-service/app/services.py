"""Everything a request handler or the reconciler needs, created once per process."""

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import make_engine, make_sessionmaker
from app.gateway import GatewayClient


@dataclass
class Services:
    settings: Settings
    engine: AsyncEngine
    sm: async_sessionmaker[AsyncSession]
    gateway: GatewayClient

    @classmethod
    def build(
        cls,
        settings: Settings,
        *,
        gateway_transport: httpx.AsyncBaseTransport | None = None,
    ) -> "Services":
        engine = make_engine(settings)
        sm = make_sessionmaker(engine)
        gateway = GatewayClient(
            settings.payment_url,
            settings.team_token,
            settings.http_timeout_seconds,
            sm,
            transport=gateway_transport,
            amount=settings.payment_amount,
        )
        return cls(settings=settings, engine=engine, sm=sm, gateway=gateway)

    async def aclose(self) -> None:
        await self.gateway.aclose()
        await self.engine.dispose()
