"""Mock of booking-service internal API. Follows contract 4.3 of docs/TZ.md exactly.

It is a real FastAPI app, so it can also be started on its own:
    TEAM_TOKEN=secret uvicorn tests.mock_booking:standalone_app --port 8001

Test helpers (not part of the contract): MockBooking.create(), .expire(), .down.
"""

import asyncio
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import FastAPI, Header, HTTPException, Request


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Booking:
    id: uuid.UUID
    seat_id: int
    status: str  # held / paid / expired / refunded
    expires_at: datetime
    paid_payment_id: str | None = None
    payment_code: str | None = None
    locked: bool = False


class MockBooking:
    def __init__(self, token: str) -> None:
        self.token = token
        self.bookings: dict[uuid.UUID, Booking] = {}
        self.seats: dict[int, str] = {}  # seat_id -> free / held / sold
        self.lock = asyncio.Lock()  # plays the role of SELECT ... FOR UPDATE
        self.down = False  # transport raises ConnectError
        self.confirm_delay = 0.0  # slow confirm (seconds)
        self.calls: list[tuple[str, str]] = []
        self.app = self._build_app()

    # ---- helpers ---------------------------------------------------------------
    def create(self, seat_id: int = 1, hold_seconds: float = 300) -> uuid.UUID:
        for other in self.bookings.values():
            if other.seat_id == seat_id:
                self._apply_expiry(other)
        b = Booking(uuid.uuid4(), seat_id, "held", _now() + timedelta(seconds=hold_seconds))
        self.bookings[b.id] = b
        self.seats[seat_id] = "held"
        return b.id

    def expire(self, booking_id: uuid.UUID) -> None:
        self.bookings[booking_id].expires_at = _now() - timedelta(seconds=1)

    def get(self, booking_id: uuid.UUID) -> Booking:
        b = self.bookings[booking_id]
        self._apply_expiry(b)
        return b

    def _seat_taken_by_other(self, b: Booking) -> bool:
        return any(
            o.id != b.id and o.seat_id == b.seat_id and o.status in ("held", "paid") for o in self.bookings.values()
        )

    def _apply_expiry(self, b: Booking) -> None:
        # lazy expiration (rule 3 of booking-service)
        if b.status == "held" and b.expires_at <= _now():
            b.status = "expired"
            if not self._seat_taken_by_other(b):
                self.seats[b.seat_id] = "free"

    def transport(self) -> httpx.AsyncBaseTransport:
        mock = self
        inner = httpx.ASGITransport(app=self.app)

        class _T(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
                if mock.down:
                    raise httpx.ConnectError("booking-service is down", request=request)
                return await inner.handle_async_request(request)

        return _T()

    # ---- contract 4.3 ------------------------------------------------------------
    def _build_app(self) -> FastAPI:
        app = FastAPI(title="booking-service mock")
        mock = self

        def check(token: str | None) -> None:
            if not token or token != mock.token:
                raise HTTPException(401, "bad token")

        def find(booking_id: str) -> Booking:
            try:
                bid = uuid.UUID(booking_id)
            except ValueError:
                raise HTTPException(404, "booking not found") from None
            b = mock.bookings.get(bid)
            if b is None:
                raise HTTPException(404, "booking not found")
            return b

        def dump(b: Booking) -> dict:
            return {"id": str(b.id), "seat_id": b.seat_id, "status": b.status, "expires_at": _iso(b.expires_at)}

        @app.get("/internal/bookings/{booking_id}")
        async def get_booking(booking_id: str, x_team_token: str | None = Header(None)):
            check(x_team_token)
            mock.calls.append(("get", booking_id))
            async with mock.lock:
                b = find(booking_id)
                mock._apply_expiry(b)
                data = dump(b)
                if b.payment_code is not None:
                    data["requires_code"] = True
                return data

        @app.post("/internal/bookings/{booking_id}/verify-code")
        async def verify_code(booking_id: str, request: Request, x_team_token: str | None = Header(None)):
            check(x_team_token)
            b = find(booking_id)
            mock._apply_expiry(b)
            if b.status != "held":
                raise HTTPException(409, "expired")
            if b.locked:
                raise HTTPException(429, "rate limited")
            if (await request.json()).get("code") != b.payment_code:
                raise HTTPException(403, "invalid")
            return {"result": "verified"}

        @app.post("/internal/bookings/{booking_id}/confirm")
        async def confirm(booking_id: str, request: Request, x_team_token: str | None = Header(None)):
            check(x_team_token)
            body = await request.json()
            if not isinstance(body, dict) or not body.get("payment_id"):
                raise HTTPException(422, "payment_id required")
            payment_id = str(body["payment_id"])
            mock.calls.append(("confirm", booking_id))
            if mock.confirm_delay:
                await asyncio.sleep(mock.confirm_delay)
            async with mock.lock:  # atomic, like FOR UPDATE on the booking row
                b = find(booking_id)
                if b.status == "held" and b.expires_at > _now():
                    b.status = "paid"
                    b.paid_payment_id = payment_id
                    mock.seats[b.seat_id] = "sold"
                    return {"result": "paid"}
                if b.status == "paid":
                    if b.paid_payment_id == payment_id:
                        return {"result": "paid"}
                    return {"result": "refund_required"}
                # expired by time / expired / refunded
                if b.status == "held":
                    b.status = "expired"
                # free the seat only if no other active booking holds/bought it
                if not mock._seat_taken_by_other(b):
                    mock.seats[b.seat_id] = "free"
                return {"result": "refund_required"}

        @app.post("/internal/bookings/{booking_id}/mark-refunded")
        async def mark_refunded(booking_id: str, request: Request, x_team_token: str | None = Header(None)):
            check(x_team_token)
            await request.json()
            mock.calls.append(("mark-refunded", booking_id))
            async with mock.lock:
                b = find(booking_id)
                if b.status != "paid":
                    b.status = "refunded"
                return {"status": b.status}

        return app


standalone = MockBooking(os.environ.get("TEAM_TOKEN", "test-team-token"))
standalone_app = standalone.app
