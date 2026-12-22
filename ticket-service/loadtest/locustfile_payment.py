"""Load test of the payment part (Yahyo). Booking part lives in loadtest/locustfile.py (Ysuf).

Run (everything goes through the public domain, like the autocheck):
    TEAM_TOKEN=... locust -f loadtest/locustfile_payment.py --host https://student7.softclub.tj \
        --headless -u 500 -r 100 -t 60s

What it checks:
  * 500 users hammer POST /bookings/{id}/pay on ONE shared booking -> only 202 / 409, never 5xx,
    and (checked in payment_db / via GET /bookings) exactly one payment for that booking (rule 4).
  * every user also books its own seat and pays it several times -> 202 / 409, never 5xx.
  * webhooks without a token -> 401 (rule 5), never 5xx.
Any 5xx is counted as a failure by Locust (rule 6).
"""

import itertools
import os
import threading
import uuid

from locust import HttpUser, between, events, task

TOKEN = os.environ.get("TEAM_TOKEN", "")
SEATS = int(os.environ.get("SEATS", "1000"))
HOLD_SECONDS = int(os.environ.get("HOLD_SECONDS", "300"))

_shared = {"booking_id": None}
_seat_counter = itertools.count(2)  # seat 1 is the shared one
_lock = threading.Lock()


@events.test_start.add_listener
def prepare(environment, **_):
    """Reset the system and create the one booking everybody will try to pay."""
    import requests

    host = environment.host.rstrip("/")
    r = requests.post(
        f"{host}/test/reset",
        json={"seats": SEATS, "hold_seconds": HOLD_SECONDS},
        headers={"X-Team-Token": TOKEN},
        timeout=30,
    )
    print("reset:", r.status_code)
    r = requests.post(f"{host}/bookings", json={"seat_id": 1}, timeout=30)
    print("shared booking:", r.status_code, r.text[:200])
    if r.status_code == 201:
        _shared["booking_id"] = r.json()["id"]


@events.test_stop.add_listener
def summary(environment, **_):
    import requests

    if _shared["booking_id"]:
        r = requests.get(f"{environment.host.rstrip('/')}/bookings/{_shared['booking_id']}", timeout=30)
        print("shared booking at the end:", r.status_code, r.text[:200])


def _check(resp, allowed):
    if resp.status_code >= 500:
        resp.failure(f"5xx: {resp.status_code} {resp.text[:200]}")
    elif resp.status_code not in allowed:
        resp.failure(f"unexpected {resp.status_code}: {resp.text[:200]}")
    else:
        resp.success()


class PayUser(HttpUser):
    wait_time = between(0.05, 0.3)

    def on_start(self):
        self.own_booking = None
        with _lock:
            seat = next(_seat_counter)
        if seat <= SEATS:
            with self.client.post("/bookings", json={"seat_id": seat}, name="POST /bookings", catch_response=True) as r:
                _check(r, {201, 409})
                if r.status_code == 201:
                    self.own_booking = r.json()["id"]

    @task(5)
    def pay_shared_booking(self):
        if not _shared["booking_id"]:
            return
        with self.client.post(
            f"/bookings/{_shared['booking_id']}/pay", name="POST /bookings/[shared]/pay", catch_response=True
        ) as r:
            _check(r, {202, 409})

    @task(3)
    def pay_own_booking(self):
        if not self.own_booking:
            return
        with self.client.post(f"/bookings/{self.own_booking}/pay", name="POST /bookings/[own]/pay", catch_response=True) as r:
            _check(r, {202, 409})

    @task(1)
    def webhook_without_token(self):
        body = {"payment_id": "fake", "order_id": str(uuid.uuid4()), "status": "succeeded"}
        with self.client.post("/webhooks/payment", json=body, name="POST /webhooks/payment (no token)", catch_response=True) as r:
            _check(r, {401})

    @task(1)
    def pay_unknown_booking(self):
        with self.client.post(f"/bookings/{uuid.uuid4()}/pay", name="POST /bookings/[unknown]/pay", catch_response=True) as r:
            _check(r, {404})
