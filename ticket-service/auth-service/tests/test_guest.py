import asyncio
import uuid

from tests.conftest import ADMIN, login


async def test_guest_handoff_is_single_use_and_limited_to_the_owner_and_booking(client):
    guest = (await client.post("/api/auth/guest")).json()
    assert guest["user"]["guest"] and guest["user"]["role"] == "buyer"
    owner = {"Authorization": "Bearer " + guest["token"]}
    foreign = {"Authorization": "Bearer " + (await client.post("/api/auth/guest")).json()["token"]}
    assert (await client.get("/api/wallet", headers=owner)).json()["user_id"] == guest["user"]["id"]
    booking = (await client.post("/api/bookings", json={"seat_id": 2}, headers=owner)).json()
    path = "/api/bookings/" + booking["id"]
    other = (await client.post("/api/bookings", json={"seat_id": 3}, headers=owner)).json()
    assert booking["payment_code"] == "1234567890"
    assert (await client.get(path, headers=owner)).json()["payment_code"] == booking["payment_code"]
    assert (await client.post(path + "/handoff", headers=foreign)).status_code == 404
    assert "payment_code" not in (await client.get(path, headers=await login(client, *ADMIN))).json()
    ticket = (await client.post(path + "/handoff", headers=owner)).json()
    assert set(ticket) == {"ticket"}
    responses = await asyncio.gather(*(client.post("/api/auth/exchange", json=ticket) for _ in range(3)))
    assert sorted(r.status_code for r in responses) == [200, 401, 401]
    session = next(r.json() for r in responses if r.status_code == 200)
    assert session["bookingId"] == booking["id"]
    scoped = {"Authorization": "Bearer " + session["token"]}
    result = await client.get(path, headers=scoped)
    assert result.status_code == 200 and "payment_code" not in result.json()
    assert (await client.get(path, headers={**owner, "Host": "student8.softclub.tj"})).status_code == 401
    for url in ("/api/me/bookings", "/api/auth/me", "/api/admin/users"):
        assert (await client.get(url, headers=scoped)).status_code == 401
    for url in (path + "/cancel", path + "/handoff", "/api/race"):
        assert (await client.post(url, headers=scoped)).status_code == 401
    assert (await client.get("/api/bookings/" + other["id"], headers=scoped)).status_code == 404
    assert (await client.get("/api/wallet", headers=scoped)).json()["user_id"] == guest["user"]["id"]
    for amount in (-1, 0, 1.5, True, 10001):
        assert (await client.post("/api/wallet/top-up", headers=scoped,
                                  json={"amount": amount, "request_id": str(uuid.uuid4())})).status_code == 422
    assert (await client.post(path + "/pay", headers=scoped, json={"code": "1111111111"})).status_code == 403
    assert (await client.post(path + "/pay", headers=scoped, json={"code": booking["payment_code"]})).status_code == 202


async def test_other_visitors_cannot_move_or_release_my_selection(client):
    async def visitor():
        return {"Authorization": "Bearer " + (await client.post("/api/auth/guest")).json()["token"]}

    owner = await visitor()
    guest = await visitor()
    booking = (await client.post("/api/bookings", json={"seat_id": 1, "film_id": 2}, headers=owner)).json()
    path = "/api/bookings/" + booking["id"]
    move = {"seat_id": 2, "film_id": 2, "replace_id": booking["id"]}
    assert (await client.post(path + "/release", headers=guest)).status_code == 404
    assert (await client.post("/api/bookings", headers=guest, json=move)).status_code == 404
    assert (await client.post("/api/bookings", headers=owner, json={**move, "film_id": 1})).status_code == 409
    ticket = (await client.post(path + "/handoff", headers=owner)).json()
    scoped = {"Authorization": "Bearer " + (await client.post("/api/auth/exchange", json=ticket)).json()["token"]}
    assert (await client.post(path + "/release", headers=scoped)).status_code == 401
    assert (await client.post("/api/bookings", headers=scoped, json=move)).status_code == 401
    assert (await client.get(path, headers=owner)).json()["status"] == "held"
    assert (await client.post("/api/bookings", headers=owner, json=move)).status_code == 201
