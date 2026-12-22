from tests.conftest import TOKEN
from tests.helpers import flush_logs, outgoing, payments, webhooks


async def test_reset_requires_token(client, booking, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    assert (await client.post("/internal/reset")).status_code == 401
    assert (await client.post("/internal/reset", headers={"X-Team-Token": "bad"})).status_code == 401
    assert len(await payments(svc)) == 1


async def test_reset_clears_all_tables(client, booking, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    await client.post("/webhooks/payment", json={"order_id": str(bid), "status": "failed"}, headers={"X-Team-Token": TOKEN})
    await flush_logs(svc)
    r = await client.post("/internal/reset", headers={"X-Team-Token": TOKEN})
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert await payments(svc) == [] and await outgoing(svc) == [] and await webhooks(svc) == []
    # works again after reset; new booking ids never collide (uuid4)
    bid2 = booking.create()
    assert (await client.post(f"/bookings/{bid2}/pay")).status_code == 202
