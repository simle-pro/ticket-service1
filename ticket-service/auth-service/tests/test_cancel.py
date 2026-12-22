from app.cancel import retry_once
from tests.conftest import ADMIN, login, signup
from tests.fakes import sell


async def _book(client, who, seat=1) -> str:
    r = await client.post("/api/bookings", json={"seat_id": seat}, headers=who)
    assert r.status_code == 201
    return r.json()["id"]


async def test_cancel_unpaid_hold_frees_the_seat(client, hall, pay):
    me = await signup(client, "alice")
    bid = await _book(client, me, 2)
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert r.status_code == 200 and r.json() == {"status": "cancelled", "refund": None}
    assert hall.seats[2] == "free" and pay.refunds == []
    again = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert again.status_code == 200
    mine = (await client.get("/api/me/bookings", headers=me)).json()
    assert mine["cancel_window_seconds"] == 1200
    assert mine["bookings"][0]["status"] == "cancelled" and mine["bookings"][0]["refunded_payment"] is False


async def test_cancel_paid_within_window_returns_money(client, hall, pay):
    me = await signup(client, "alice")
    bid = await _book(client, me)
    sell(hall, bid, paid_ago=60)
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert r.json() == {"status": "cancelled", "refund": "refunded"}
    assert pay.refunds == [(bid, f"pay-{bid[:8]}")]
    item = (await client.get("/api/me/bookings", headers=me)).json()["bookings"][0]
    assert item["status"] == "refunded" and item["refunded_payment"] and item["paid_at"]


async def test_too_late_for_buyer_but_not_for_admin(client, hall, pay):
    me = await signup(client, "alice")
    bid = await _book(client, me)
    sell(hall, bid, paid_ago=1201)
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert r.status_code == 409 and "20 минут" in r.json()["detail"]
    assert hall.bookings[bid]["status"] == "paid" and pay.refunds == []
    bob = await signup(client, "bob")
    assert (await client.post(f"/api/bookings/{bid}/cancel", headers=bob)).status_code == 404
    admin = await login(client, *ADMIN)
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=admin)
    assert r.status_code == 200 and r.json()["refund"] == "refunded"


async def test_expired_hold_cannot_be_cancelled(client, hall):
    me = await signup(client, "alice")
    bid = await _book(client, me)
    hall.bookings[bid]["status"] = "expired"
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert r.status_code == 409 and r.json()["detail"] == "Эту бронь уже нельзя отменить"


async def test_refund_is_finished_later_when_payments_are_down(app, client, hall, pay):
    me = await signup(client, "alice")
    bid = await _book(client, me)
    sell(hall, bid)
    pay.down = True
    r = await client.post(f"/api/bookings/{bid}/cancel", headers=me)
    assert r.status_code == 200 and r.json() == {"status": "cancelled", "refund": "pending"}
    assert hall.seats[1] == "free"
    pay.down = False
    assert await retry_once(app.state.svc, older_than_seconds=0) == 1
    assert pay.refunds == [(bid, f"pay-{bid[:8]}")]
    assert await retry_once(app.state.svc, older_than_seconds=0) == 0


async def test_booking_down_is_503_and_nothing_is_left_behind(app, client, hall):
    me = await signup(client, "alice")
    bid = await _book(client, me)
    hall.down = True
    assert (await client.post(f"/api/bookings/{bid}/cancel", headers=me)).status_code == 503
    hall.down = False
    assert await retry_once(app.state.svc, older_than_seconds=0) == 0
    assert hall.bookings[bid]["status"] == "held"


async def test_change_password(client):
    me = await signup(client, "alice", "first-pass-1")
    bad = await client.post("/api/auth/password", json={"old_password": "nope", "new_password": "second-pass-2"}, headers=me)
    assert bad.status_code == 400
    short = await client.post("/api/auth/password", json={"old_password": "first-pass-1", "new_password": "x"}, headers=me)
    assert short.status_code == 422
    ok = await client.post("/api/auth/password", json={"old_password": "first-pass-1", "new_password": "second-pass-2"}, headers=me)
    assert ok.status_code == 200
    assert (await client.post("/api/auth/login", json={"username": "alice", "password": "first-pass-1"})).status_code == 401
    await login(client, "alice", "second-pass-2")
