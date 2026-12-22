"""POST /webhooks/payment — TZ 6.3, rules 4 and 5."""

import asyncio
import json

from tests.conftest import TOKEN
from tests.helpers import payments, webhooks

H = {"X-Team-Token": TOKEN}


async def _pay(client, booking, seat=1):
    bid = booking.create(seat_id=seat)
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    [p] = await payments(client.app.state.svc, bid)
    return bid, p


def _body(bid, p, status="succeeded"):
    return {"payment_id": p.external_payment_id, "order_id": str(bid), "status": status}


async def test_without_token_401_and_logged_first(client, booking, svc):
    bid, p = await _pay(client, booking)
    r = await client.post("/webhooks/payment", json=_body(bid, p))
    assert r.status_code == 401
    r = await client.post("/webhooks/payment", json=_body(bid, p), headers={"X-Team-Token": "wrong"})
    assert r.status_code == 401
    logs = await webhooks(svc)
    assert len(logs) == 2 and all(l.response_status == 401 and l.token_ok is False for l in logs)
    assert json.loads(logs[0].body)["order_id"] == str(bid)
    assert all("wrong" not in json.dumps(l.headers) for l in logs)  # token is not logged
    assert (await payments(svc, bid))[0].status == "processing"  # nothing changed
    assert booking.get(bid).status == "held"


async def test_succeeded_webhook_sells_seat(client, booking, svc):
    bid, p = await _pay(client, booking, seat=5)
    r = await client.post("/webhooks/payment", json=_body(bid, p), headers=H)
    assert r.status_code == 200 and r.json()["result"] == "paid"
    assert booking.get(bid).status == "paid" and booking.seats[5] == "sold"
    [log] = await webhooks(svc)
    assert log.token_ok and log.response_status == 200 and log.result == "paid"
    assert "x-team-token" not in {k.lower() for k in log.headers}


async def test_repeated_webhook_changes_nothing(client, booking, svc):
    bid, p = await _pay(client, booking)
    for _ in range(3):
        assert (await client.post("/webhooks/payment", json=_body(bid, p), headers=H)).status_code == 200
    rs = await asyncio.gather(*[client.post("/webhooks/payment", json=_body(bid, p), headers=H) for _ in range(20)])
    assert {r.status_code for r in rs} == {200}
    rows = await payments(svc, bid)
    assert len(rows) == 1 and rows[0].counted
    assert len([c for c in booking.calls if c[0] == "confirm"]) == 1
    assert len(await webhooks(svc)) == 23  # every webhook is logged


async def test_webhook_after_expiry_refunds(client, booking, gateway, svc):
    bid, p = await _pay(client, booking, seat=8)
    gateway.set_status(p.external_payment_id, "succeeded")
    booking.expire(bid)
    r = await client.post("/webhooks/payment", json=_body(bid, p), headers=H)
    assert r.status_code == 200 and r.json()["result"] == "refund_done"
    [row] = await payments(svc, bid)
    assert row.status == "refunded" and not row.counted
    assert gateway.payments[p.external_payment_id].refunded
    assert booking.get(bid).status == "refunded" and booking.seats[8] == "free"


async def test_failed_then_pay_again(client, booking, gateway, svc):
    bid, p = await _pay(client, booking)
    r = await client.post("/webhooks/payment", json=_body(bid, p, "failed"), headers=H)
    assert r.status_code == 200 and r.json()["result"] == "failed"
    assert booking.get(bid).status == "held"
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    rows = await payments(svc, bid)
    assert sorted(r.status for r in rows) == ["failed", "processing"]
    new = next(r for r in rows if r.status == "processing")
    r = await client.post("/webhooks/payment", json=_body(bid, new), headers=H)
    assert r.json()["result"] == "paid" and booking.get(bid).status == "paid"


async def test_unknown_order_404(client):
    import uuid

    r = await client.post("/webhooks/payment", json={"payment_id": "x", "order_id": str(uuid.uuid4()), "status": "succeeded"}, headers=H)
    assert r.status_code == 404
    r = await client.post("/webhooks/payment", json={"payment_id": "x", "order_id": "nope", "status": "succeeded"}, headers=H)
    assert r.status_code == 404


async def test_bad_body_is_400_not_500(client, svc):
    assert (await client.post("/webhooks/payment", content=b"{not json", headers=H)).status_code == 400
    assert (await client.post("/webhooks/payment", json=[1, 2], headers=H)).status_code == 400
    assert (await client.post("/webhooks/payment", json={"status": "succeeded"}, headers=H)).status_code == 400
    assert len(await webhooks(svc)) == 3


async def test_webhook_before_pay_answer(client, booking, gateway, svc):
    """Gateway sends the webhook while POST /payments is still running."""
    bid = booking.create()
    gateway.create_delay = 0.3
    pay = asyncio.create_task(client.post(f"/bookings/{bid}/pay"))
    for _ in range(100):
        await asyncio.sleep(0.01)
        if gateway.by_order(bid):
            break
    ext = gateway.by_order(bid)[0]
    ext.status = "succeeded"
    r = await client.post("/webhooks/payment", json={"payment_id": ext.id, "order_id": str(bid), "status": "succeeded"}, headers=H)
    assert r.status_code == 200 and r.json()["result"] == "paid"
    assert (await pay).status_code == 202
    [row] = await payments(svc, bid)
    assert row.external_payment_id == ext.id and row.status == "succeeded" and row.counted


async def test_pending_status_ignored(client, booking, svc):
    bid, p = await _pay(client, booking)
    r = await client.post("/webhooks/payment", json=_body(bid, p, "pending"), headers=H)
    assert r.status_code == 200
    assert (await payments(svc, bid))[0].status == "processing"


async def test_booking_down_webhook_is_200_and_deferred(client, booking, svc):
    bid, p = await _pay(client, booking)
    booking.down = True
    r = await client.post("/webhooks/payment", json=_body(bid, p), headers=H)
    assert r.status_code == 200 and r.json()["result"] == "confirm_deferred"
    assert (await payments(svc, bid))[0].status == "processing"


async def test_100_duplicates_during_slow_confirm_are_all_logged(client, booking, svc):
    """Waiters on the payment row lock must not starve the log writes (separate log pool)."""
    bid, p = await _pay(client, booking)
    booking.confirm_delay = 1.0
    rs = await asyncio.gather(*[client.post("/webhooks/payment", json=_body(bid, p), headers=H) for _ in range(100)])
    assert {r.status_code for r in rs} == {200}
    logs = await webhooks(svc)
    assert len(logs) == 100 and all(l.response_status == 200 for l in logs)
    rows = await payments(svc, bid)
    assert len(rows) == 1 and rows[0].counted
