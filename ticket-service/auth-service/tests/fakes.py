"""In-memory booking-service and payment-service with the same answers as the real ones."""

import json
import uuid

import httpx

TOKEN = "team-token-for-tests"


class FakeHall:
    def __init__(self, seats: int = 10) -> None:
        self.down = False
        self.reset_status = 200
        self.calls: list[httpx.Request] = []
        self.reset(seats)

    def reset(self, seats: int) -> None:
        self.films = {film: dict.fromkeys(range(1, seats + 1), "free") for film in range(1, 5)}
        self.seats = self.films[1]
        self.bookings: dict[str, dict] = {}
        self.extra: dict[str, dict] = {}  # paid_at / payment ids, as booking-service keeps them

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.down:
            raise httpx.ConnectError("down", request=request)
        path, method = request.url.path, request.method
        internal = path.startswith("/internal") or path == "/test/reset"
        if internal and request.headers.get("x-team-token") != TOKEN:
            return httpx.Response(401, json={"detail": "Invalid team token"})
        if path == "/seats":
            seats = self.films[int(request.url.params.get("film_id", 1))]
            return httpx.Response(200, json=[{"id": i, "status": s} for i, s in seats.items()])
        if path == "/test/reset":
            if self.reset_status != 200:
                return httpx.Response(self.reset_status, json={"detail": "retry"})
            self.reset(json.loads(request.content)["seats"])
            return httpx.Response(200, json={"status": "ok"})
        if path in ("/bookings", "/internal/bookings") and method == "POST":
            payload = json.loads(request.content)
            seat = payload["seat_id"]
            film = payload.get("film_id", 1)
            seats = self.films[film]
            if seat not in seats:
                return httpx.Response(404, json={"detail": "Seat not found"})
            if seats[seat] != "free":
                return httpx.Response(409, json={"detail": "Seat already occupied"})
            seats[seat] = "held"
            b = {"id": str(uuid.uuid4()), "seat_id": seat, "status": "held", "expires_at": "2027-01-01T00:05:00Z"}
            if film != 1:
                b["film_id"] = film
            self.bookings[b["id"]] = b
            if internal:
                return httpx.Response(201, json={**b, "payment_code": "1234567890"})
            return httpx.Response(201, json=b)
        if path == "/internal/bookings":
            items = [{**b, "created_at": "2027-01-01T00:00:00Z", "paid_payment_id": None, "paid_at": None, "valid_until": None}
                     for b in reversed(list(self.bookings.values()))]
            return httpx.Response(200, json=items)
        if path.startswith("/internal/bookings/") and path.endswith("/cancel"):
            bid = path.split("/")[3]
            b = self.bookings.get(bid)
            if b is None:
                return httpx.Response(404, json={"detail": "Booking not found"})
            x = self.extra.setdefault(bid, {})
            window = json.loads(request.content).get("window_seconds")
            if b["status"] == "cancelled" or (b["status"] == "refunded" and x.get("refund_payment_id")):
                return httpx.Response(200, json={"result": "cancelled", "status": b["status"], "payment_id": x.get("refund_payment_id")})
            if b["status"] == "paid":
                if window is not None and x.get("paid_ago", 0) > window:
                    return httpx.Response(409, json={"detail": "late", "reason": "too_late"})
                x["refund_payment_id"] = x.pop("paid_payment_id")
            elif b["status"] != "held":
                return httpx.Response(409, json={"detail": "no", "reason": "not_cancellable"})
            b["status"] = "cancelled"
            self.films[b.get("film_id", 1)][b["seat_id"]] = "free"
            return httpx.Response(200, json={"result": "cancelled", "status": "cancelled", "payment_id": x.get("refund_payment_id")})
        if path.startswith("/internal/bookings/") and path.endswith("/details"):
            bid = path.split("/")[3]
            b = self.bookings.get(bid)
            if b is None:
                return httpx.Response(404, json={"detail": "Booking not found"})
            x = self.extra.get(bid, {})
            return httpx.Response(200, json={**b, "payment_code": "1234567890", "created_at": "2027-01-01T00:00:00Z", "paid_at": x.get("paid_at"),
                                             "cancelled_at": None, "refund_payment_id": x.get("refund_payment_id")})
        for prefix in ("/internal/bookings/", "/bookings/"):
            if path.startswith(prefix):
                b = self.bookings.get(path.removeprefix(prefix))
                return httpx.Response(200, json=b) if b else httpx.Response(404, json={"detail": "Booking not found"})
        return httpx.Response(404, json={"detail": "Not Found"})


class FakePayments:
    def __init__(self, hall: FakeHall) -> None:
        self.hall = hall
        self.pays: list[str] = []
        self.refunds: list[tuple[str, str]] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if self.down:
            raise httpx.ConnectError("down", request=request)
        if (path.startswith("/internal/") or path.endswith("/pay")) and request.headers.get("x-team-token") != TOKEN:
            return httpx.Response(401)
        if path.startswith("/internal/bookings/") and path.endswith("/payment-status"):
            return httpx.Response(200, json={"payment_status": None, "receipt": None})
        if path.startswith("/internal/wallets/"):
            return httpx.Response(200, json={"user_id": path.split("/")[3], "balance": 500})
        if path.startswith("/internal/bookings/") and path.endswith("/refund"):
            bid = path.split("/")[3]
            pid = json.loads(request.content)["payment_id"]
            if (bid, pid) not in self.refunds:
                self.refunds.append((bid, pid))
            self.hall.bookings[bid]["status"] = "refunded"
            return httpx.Response(200, json={"result": "refunded", "step": "refund_done"})
        if path == "/internal/payments":
            if request.headers.get("x-team-token") != TOKEN:
                return httpx.Response(401, json={"detail": "invalid token"})
            return httpx.Response(200, json={"payments": [
                {"id": f"p{i}", "booking_id": b, "status": "processing", "counted": False} for i, b in enumerate(self.pays)
            ]})
        if path.startswith("/bookings/") and path.endswith("/pay"):
            bid = path.split("/")[2]
            b = self.hall.bookings.get(bid)
            if b is None:
                return httpx.Response(404, json={"detail": "booking not found"})
            if json.loads(request.content)["code"] != "1234567890":
                return httpx.Response(403, json={"detail": "Неверный код оплаты"})
            if bid not in self.pays:
                self.pays.append(bid)
            return httpx.Response(202, json=b)
        return httpx.Response(404, json={"detail": "Not Found"})


def sell(hall: FakeHall, booking_id: str, paid_ago: int = 0) -> None:
    """The payment went through: the booking is paid, as after a real webhook."""
    hall.bookings[booking_id]["status"] = "paid"
    booking = hall.bookings[booking_id]
    hall.films[booking.get("film_id", 1)][booking["seat_id"]] = "sold"
    hall.extra[booking_id] = {"paid_payment_id": f"pay-{booking_id[:8]}", "paid_at": "2027-01-01T00:01:00Z", "paid_ago": paid_ago}
