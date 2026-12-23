from tests.conftest import ADMIN, login, signup


async def test_buyer_is_not_admin(client):
    me = await signup(client, "alice")
    for method, path in (("GET", "/api/admin/overview"), ("GET", "/api/admin/bookings"), ("GET", "/api/admin/payments"),
                         ("GET", "/api/admin/users"), ("POST", "/api/admin/reset")):
        assert (await client.request(method, path, headers=me, json={"seats": 1, "hold_seconds": 1})).status_code == 403


async def test_overview_bookings_payments(client, hall):
    alice = await signup(client, "alice")
    admin = await login(client, *ADMIN)
    mine = (await client.post("/api/bookings", json={"seat_id": 2}, headers=alice)).json()["id"]
    hall(__import__("httpx").Request("POST", "http://x/bookings", json={"seat_id": 5}))  # booked through the public API
    await client.post(f"/api/bookings/{mine}/pay", json={"code": "1234567890"}, headers=alice)

    ov = (await client.get("/api/admin/overview", headers=admin)).json()
    assert ov["seats"] == {"total": 10, "free": 8, "held": 2, "sold": 0}
    assert ov["users"] == {"total": 2, "admins": 1}

    items = (await client.get("/api/admin/bookings", headers=admin)).json()["bookings"]
    owners = {i["seat_id"]: i["username"] for i in items}
    assert owners == {2: "alice", 5: None}

    payments = (await client.get("/api/admin/payments", headers=admin)).json()["payments"]
    assert [(p["booking_id"], p["username"], p["seat_id"]) for p in payments] == [(mine, "alice", 2)]


async def test_users_roles_and_blocking(client):
    alice = await signup(client, "alice")
    admin = await login(client, *ADMIN)
    users = (await client.get("/api/admin/users", headers=admin)).json()["users"]
    by_name = {u["username"]: u for u in users}
    assert by_name["boss"]["role"] == "admin" and by_name["alice"]["bookings"] == 0

    aid = by_name["alice"]["id"]
    r = await client.patch(f"/api/admin/users/{aid}", json={"role": "admin"}, headers=admin)
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert (await client.get("/api/admin/users", headers=alice)).status_code == 200  # takes effect at once

    r = await client.patch(f"/api/admin/users/{aid}", json={"role": "buyer", "blocked": True}, headers=admin)
    assert r.json()["blocked"] is True
    assert (await client.get("/api/auth/me", headers=alice)).status_code == 403
    assert (await client.post("/api/auth/login", json={"username": "alice", "password": "password-123"})).status_code == 403

    boss_id = by_name["boss"]["id"]
    assert (await client.patch(f"/api/admin/users/{boss_id}", json={"role": "buyer"}, headers=admin)).status_code == 400
    assert (await client.patch(f"/api/admin/users/{aid}", json={"role": "king"}, headers=admin)).status_code == 422
    assert (await client.patch("/api/admin/users/nope", json={"blocked": False}, headers=admin)).status_code == 404


async def test_reset_uses_server_token(client, hall):
    alice = await signup(client, "alice")
    admin = await login(client, *ADMIN)
    await client.post("/api/bookings", json={"seat_id": 1}, headers=alice)
    r = await client.post("/api/admin/reset", json={"seats": 30, "hold_seconds": 60}, headers=admin)
    assert r.status_code == 200 and len(hall.seats) == 30
    assert hall.calls[-1].headers["x-team-token"]  # the browser never needed the token
    users = (await client.get("/api/admin/users", headers=admin)).json()["users"]
    assert all(u["bookings"] == 0 for u in users)
    hall.reset_status = 409
    assert (await client.post("/api/admin/reset", json={"seats": 5, "hold_seconds": 60}, headers=admin)).status_code == 409
    assert (await client.post("/api/admin/reset", json={"seats": 0, "hold_seconds": 60}, headers=admin)).status_code == 422
