"""Calls to booking-service and payment-service. Any network failure becomes UpstreamDown (→ 503)."""

from typing import Any

import httpx


class UpstreamDown(Exception):
    def __init__(self, service: str) -> None:
        super().__init__(service)
        self.service = service


class Upstream:
    def __init__(self, name: str, client: httpx.AsyncClient) -> None:
        self.name = name
        self.client = client

    async def request(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            resp = await self.client.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise UpstreamDown(self.name) from exc
        if resp.status_code >= 500:
            raise UpstreamDown(self.name)
        return resp

    async def json(self, method: str, path: str, **kw: Any) -> Any:
        """For internal calls that must answer 200 with JSON."""
        resp = await self.request(method, path, **kw)
        if resp.status_code != 200:
            raise UpstreamDown(self.name)
        try:
            return resp.json()
        except ValueError as exc:
            raise UpstreamDown(self.name) from exc


def body_of(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return {"detail": resp.text[:200]}
