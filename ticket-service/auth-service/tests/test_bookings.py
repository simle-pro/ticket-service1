import time

from tests.conftest import ADMIN, login, signup


async def test_buying_needs_an_account(client):
    assert (await client.post("/api/bookings", json={"seat_id": 1})).status_code == 401


async def test_booking_responses_include_a_precise_clock_for_the_countdown(client):
    me = await signup(client, "clock")
    start = time.time_ns() // 1_000_000
    reservation = await client.post("/api/bookings", json={"seat_id": 1}, headers=me)
    assert reservation.status_code == 201
    details = await client.get(f"/api/bookings/{reservation.json()['id']}", headers=me)
    tickets = await client.get("/api/me/bookings", headers=me)
    assert details.status_code == tickets.status_code == 200
    for result in (reservation, details, tickets):
        assert start <= int(result.headers["X-Server-Time-Ms"]) <= time.time_ns() // 1_000_000


async def test_reserve_pay_and_my_bookings(client, hall, pay):
    me = await signup(client, "alice")
    r = await client.post("/api/bookings", json={"seat_id": 3}, headers=me)
    assert r.status_code == 201 and r.json()["seat_id"] == 3
    bid = r.json()["id"]
    assert (await client.post("/api/bookings", json={"seat_id": 3}, headers=me)).status_code == 409
    assert (await client.post("/api/bookings", json={"seat_id": 99}, headers=me)).status_code == 404
    assert (await client.get(f"/api/bookings/{bid}", headers=me)).json()["status"] == "held"
    assert (await client.post(f"/api/bookings/{bid}/pay", json={"code": "1234567890"}, headers=me)).status_code == 202
    assert pay.pays == [bid]
    mine = (await client.get("/api/me/bookings", headers=me)).json()["bookings"]
    assert [b["id"] for b in mine] == [bid] and mine[0]["created_at"].endswith("Z")


async def test_strangers_cannot_touch_my_booking(client, pay):
    alice = await signup(client, "alice")
    bob = await signup(client, "bob")
    bid = (await client.post("/api/bookings", json={"seat_id": 1}, headers=alice)).json()["id"]
    assert (await client.get(f"/api/bookings/{bid}", headers=bob)).status_code == 404
    assert (await client.post(f"/api/bookings/{bid}/pay", json={"code": "1234567890"}, headers=bob)).status_code == 404
    assert (await client.get("/api/me/bookings", headers=bob)).json()["bookings"] == []
    assert (await client.post("/api/bookings/not-a-uuid/pay", json={"code": "1234567890"}, headers=bob)).status_code == 404
    assert pay.pays == []
    admin = await login(client, *ADMIN)  # even admins cannot charge another buyer
    assert (await client.post(f"/api/bookings/{bid}/pay", json={"code": "1234567890"}, headers=admin)).status_code == 404


async def test_hall_reset_drops_old_bookings(client, hall):
    me = await signup(client, "alice")
    await client.post("/api/bookings", json={"seat_id": 1}, headers=me)
    hall.reset(10)  # e.g. the autotest called /test/reset directly
    assert (await client.get("/api/me/bookings", headers=me)).json()["bookings"] == []


async def test_upstream_down_is_503(client, hall):
    me = await signup(client, "alice")
    hall.down = True
    r = await client.post("/api/bookings", json={"seat_id": 1}, headers=me)
    assert r.status_code == 503 and "недоступен" in r.json()["detail"]


async def test_film_selection_survives_account_and_admin_workflows(client):
    buyer = await signup(client, "alice")
    admin = await login(client, *ADMIN)
    first = await client.post("/api/bookings", json={"seat_id": 3}, headers=buyer)
    assert first.status_code == 201 and first.json()["film_id"] == 1
    second = await client.post("/api/bookings", json={"seat_id": 3, "film_id": 4}, headers=buyer)
    assert second.status_code == 201 and second.json()["film_id"] == 4
    bid = second.json()["id"]
    detail = await client.get(f"/api/bookings/{bid}", headers=buyer)
    assert detail.json()["film_id"] == 4
    paid = await client.post(f"/api/bookings/{bid}/pay", json={"code": "1234567890"}, headers=buyer)
    assert paid.status_code == 202 and paid.json()["film_id"] == 4
    for url, headers in [("/api/me/bookings", buyer), ("/api/admin/bookings", admin)]:
        items = (await client.get(url, headers=headers)).json()["bookings"]
        assert {(b["film_id"], b["seat_id"]) for b in items} == {(1, 3), (4, 3)}
    payment = (await client.get("/api/admin/payments", headers=admin)).json()["payments"][0]
    assert (payment["film_id"], payment["seat_id"]) == (4, 3)
    assert (await client.post(f"/api/bookings/{bid}/cancel", headers=buyer)).status_code == 200
    for film in range(1, 5):
        overview = await client.get("/api/admin/overview", params={"film_id": film}, headers=admin)
        assert overview.json()["film_id"] == film
        assert overview.json()["seats"]["held"] == (1 if film == 1 else 0)
    unknown = await client.post("/api/bookings", json={"seat_id": 1, "film_id": 5}, headers=buyer)
    assert unknown.status_code == 422
    assert (await client.get("/api/admin/overview?film_id=0", headers=admin)).status_code == 422
