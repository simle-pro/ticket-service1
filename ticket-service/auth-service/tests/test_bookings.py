from tests.conftest import ADMIN, login, signup


async def test_buying_needs_an_account(client):
    assert (await client.post("/api/bookings", json={"seat_id": 1})).status_code == 401


async def test_reserve_pay_and_my_bookings(client, hall, pay):
    me = await signup(client, "alice")
    r = await client.post("/api/bookings", json={"seat_id": 3}, headers=me)
    assert r.status_code == 201 and r.json()["seat_id"] == 3
    bid = r.json()["id"]
    assert (await client.post("/api/bookings", json={"seat_id": 3}, headers=me)).status_code == 409
    assert (await client.post("/api/bookings", json={"seat_id": 99}, headers=me)).status_code == 404
    assert (await client.get(f"/api/bookings/{bid}", headers=me)).json()["status"] == "held"
    assert (await client.post(f"/api/bookings/{bid}/pay", headers=me)).status_code == 202
    assert pay.pays == [bid]
    mine = (await client.get("/api/me/bookings", headers=me)).json()["bookings"]
    assert [b["id"] for b in mine] == [bid] and mine[0]["created_at"].endswith("Z")


async def test_strangers_cannot_touch_my_booking(client, pay):
    alice = await signup(client, "alice")
    bob = await signup(client, "bob")
    bid = (await client.post("/api/bookings", json={"seat_id": 1}, headers=alice)).json()["id"]
    assert (await client.get(f"/api/bookings/{bid}", headers=bob)).status_code == 404
    assert (await client.post(f"/api/bookings/{bid}/pay", headers=bob)).status_code == 404
    assert (await client.get("/api/me/bookings", headers=bob)).json() == {"bookings": []}
    assert (await client.post("/api/bookings/not-a-uuid/pay", headers=bob)).status_code == 404
    assert pay.pays == []
    admin = await login(client, *ADMIN)  # the admin can do everything
    assert (await client.post(f"/api/bookings/{bid}/pay", headers=admin)).status_code == 202


async def test_hall_reset_drops_old_bookings(client, hall):
    me = await signup(client, "alice")
    await client.post("/api/bookings", json={"seat_id": 1}, headers=me)
    hall.reset(10)  # e.g. the autotest called /test/reset directly
    assert (await client.get("/api/me/bookings", headers=me)).json() == {"bookings": []}


async def test_upstream_down_is_503(client, hall):
    me = await signup(client, "alice")
    hall.down = True
    r = await client.post("/api/bookings", json={"seat_id": 1}, headers=me)
    assert r.status_code == 503 and "недоступен" in r.json()["detail"]
