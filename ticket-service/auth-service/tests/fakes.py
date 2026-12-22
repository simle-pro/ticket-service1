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
        self.seats = {i: "free" for i in range(1, seats + 1)}
        self.bookings: dict[str, dict] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.down:
            raise httpx.ConnectError("down", request=request)
        path, method = request.url.path, request.method
        internal = path.startswith("/internal") or path == "/test/reset"
        if internal and request.headers.get("x-team-token") != TOKEN:
            return httpx.Response(401, json={"detail": "Invalid team token"})
        if path == "/seats":
            return httpx.Response(200, json=[{"id": i, "status": s} for i, s in self.seats.items()])
        if path == "/test/reset":
            if self.reset_status != 200:
                return httpx.Response(self.reset_status, json={"detail": "retry"})
            self.reset(json.loads(request.content)["seats"])
            return httpx.Response(200, json={"status": "ok"})
        if path == "/bookings" and method == "POST":
            seat = json.loads(request.content)["seat_id"]
            if seat not in self.seats:
                return httpx.Response(404, json={"detail": "Seat not found"})
            if self.seats[seat] != "free":
                return httpx.Response(409, json={"detail": "Seat already occupied"})
            self.seats[seat] = "held"
            b = {"id": str(uuid.uuid4()), "seat_id": seat, "status": "held", "expires_at": "2027-01-01T00:05:00Z"}
            self.bookings[b["id"]] = b
            return httpx.Response(201, json=b)
        if path == "/internal/bookings":
            items = [{**b, "created_at": "2027-01-01T00:00:00Z", "paid_payment_id": None, "paid_at": None, "valid_until": None}
                     for b in reversed(list(self.bookings.values()))]
            return httpx.Response(200, json=items)
        for prefix in ("/internal/bookings/", "/bookings/"):
            if path.startswith(prefix):
                b = self.bookings.get(path.removeprefix(prefix))
                return httpx.Response(200, json=b) if b else httpx.Response(404, json={"detail": "Booking not found"})
        return httpx.Response(404, json={"detail": "Not Found"})


class FakePayments:
    def __init__(self, hall: FakeHall) -> None:
        self.hall = hall
        self.pays: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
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
            if bid not in self.pays:
                self.pays.append(bid)
            return httpx.Response(202, json=b)
        return httpx.Response(404, json={"detail": "Not Found"})
