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


async def test_payments_list_for_admin(client, booking, svc):
    assert (await client.get("/internal/payments")).status_code == 401
    b1, b2 = booking.create(), booking.create()
    await client.post(f"/bookings/{b1}/pay")
    await client.post(f"/bookings/{b2}/pay")
    r = await client.get("/internal/payments", headers={"X-Team-Token": TOKEN})
    assert r.status_code == 200
    items = r.json()["payments"]
    assert {i["booking_id"] for i in items} == {str(b1), str(b2)}
    assert all(i["created_at"].endswith("Z") and i["status"] for i in items)
    one = await client.get(f"/internal/payments?booking_id={b1}", headers={"X-Team-Token": TOKEN})
    assert [i["booking_id"] for i in one.json()["payments"]] == [str(b1)]
    bad = await client.get("/internal/payments?booking_id=nope", headers={"X-Team-Token": TOKEN})
    assert bad.json() == {"payments": []}
    assert (await client.get("/internal/payments?limit=0", headers={"X-Team-Token": TOKEN})).status_code == 422


async def test_refund_for_cancelled_booking(client, booking, gateway, svc):
    gateway.auto_status = "succeeded"
    bid = booking.create()
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    p = (await payments(svc))[0]
    assert p.counted and booking.get(bid).status == "paid"
    url = f"/internal/bookings/{bid}/refund"
    body = {"payment_id": str(p.id)}
    assert (await client.post(url, json=body)).status_code == 401
    booking.get(bid).status = "cancelled"  # booking-service has already cancelled it
    r = await client.post(url, json=body, headers={"X-Team-Token": TOKEN})
    assert r.status_code == 200 and r.json()["result"] == "refunded"
    assert gateway.payments[p.external_payment_id].refunded
    assert booking.get(bid).status == "refunded"
    p = (await payments(svc))[0]
    assert p.status == "refunded" and not p.counted and p.booking_marked_refunded
    again = await client.post(url, json=body, headers={"X-Team-Token": TOKEN})
    assert again.json()["result"] == "refunded" and len(gateway.refund_calls) == 1
    other = await client.post(url, json={"payment_id": "nope"}, headers={"X-Team-Token": TOKEN})
    assert other.status_code == 404


async def test_refund_for_cancelled_booking_finishes_later(client, booking, gateway, svc):
    from app.reconciler import reconcile_once

    gateway.auto_status = "succeeded"
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    p = (await payments(svc))[0]
    booking.get(bid).status = "cancelled"
    gateway.refund_down = True
    r = await client.post(f"/internal/bookings/{bid}/refund", json={"payment_id": str(p.id)}, headers={"X-Team-Token": TOKEN})
    assert r.status_code == 200 and r.json()["result"] == "refunding"
    gateway.refund_down = False
    svc.settings.reconcile_after_seconds = 0
    await reconcile_once(svc)
    p = (await payments(svc))[0]
    assert p.status == "refunded" and p.booking_marked_refunded
    assert booking.get(bid).status == "refunded"


async def test_refund_of_unpaid_payment_is_409(client, booking, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")  # still processing
    p = (await payments(svc))[0]
    r = await client.post(f"/internal/bookings/{bid}/refund", json={"payment_id": str(p.id)}, headers={"X-Team-Token": TOKEN})
    assert r.status_code == 409
