import asyncio

import httpx

from app.application.errors import PaymentResetFailed


class HttpPayments:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def reset(self) -> None:
        try:
            async with asyncio.timeout(24):
                for attempt in range(3):
                    response = await self.client.post("/internal/reset", timeout=17)
                    if response.status_code == 200:
                        return
                    if response.status_code != 409 or attempt == 2:
                        break
                    await asyncio.sleep(0.2 * (attempt + 1))
        except (httpx.RequestError, TimeoutError) as exc:
            raise PaymentResetFailed from exc
        raise PaymentResetFailed
