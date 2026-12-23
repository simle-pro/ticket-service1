"""Client of booking-service internal API (contract: docs/API.md, TZ section 4.3).

  GET  /internal/bookings/{id}                -> 200 {id, seat_id, status, expires_at} / 404
  POST /internal/bookings/{id}/confirm        {"payment_id"} -> 200 {"result": "paid"|"refund_required"} / 404
  POST /internal/bookings/{id}/mark-refunded  {"payment_id"} -> 200 / 404
Every call carries X-Team-Token.
"""

import uuid
from typing import Any, Literal, cast

from app.http import LoggedClient, UpstreamUnavailable, json_or_none

PAID: Literal["paid"] = "paid"
REFUND_REQUIRED: Literal["refund_required"] = "refund_required"
NOT_FOUND: Literal["not_found"] = "not_found"


class BookingClient(LoggedClient):
    target = "booking"
    log_before_request = False  # internal calls: one row after the call, written in batches

    async def get_booking(self, booking_id: uuid.UUID) -> dict[str, Any] | None:
        resp = await self.request("GET", f"/internal/bookings/{booking_id}")
        if resp.status_code == 404:
            return None
        data = json_or_none(resp)
        if resp.status_code != 200 or not isinstance(data, dict) or "status" not in data:
            raise UpstreamUnavailable(f"GET booking: HTTP {resp.status_code}")
        return data

    async def verify_code(self, booking_id: uuid.UUID, code: str) -> int:
        resp = await self.request(
            "POST", f"/internal/bookings/{booking_id}/verify-code", json={"code": code}, sensitive=True
        )
        if resp.status_code in (403, 404, 409, 429):
            return resp.status_code
        if resp.status_code != 200 or json_or_none(resp) != {"result": "verified"}:
            raise UpstreamUnavailable("Code verification unavailable")
        return 200

    async def confirm(self, booking_id: uuid.UUID, payment_id: uuid.UUID) -> Literal["paid", "refund_required", "not_found"]:
        resp = await self.request(
            "POST", f"/internal/bookings/{booking_id}/confirm", json={"payment_id": str(payment_id)}
        )
        if resp.status_code == 404:
            return NOT_FOUND
        data = json_or_none(resp)
        result = data.get("result") if isinstance(data, dict) else None
        if resp.status_code != 200 or result not in (PAID, REFUND_REQUIRED):
            raise UpstreamUnavailable(f"confirm: HTTP {resp.status_code} result={result!r}")
        return cast(Literal["paid", "refund_required"], result)

    async def mark_refunded(self, booking_id: uuid.UUID, payment_id: uuid.UUID) -> Literal["ok", "not_found"]:
        resp = await self.request(
            "POST", f"/internal/bookings/{booking_id}/mark-refunded", json={"payment_id": str(payment_id)}
        )
        if resp.status_code == 404:
            return NOT_FOUND
        if resp.status_code != 200:
            raise UpstreamUnavailable(f"mark-refunded: HTTP {resp.status_code}")
        return "ok"


def public_booking(data: dict[str, Any]) -> dict[str, Any]:
    """Booking in the public format of the TZ: {id, seat_id, status, expires_at}."""
    return {k: data.get(k) for k in ("id", "seat_id", "status", "expires_at")}
