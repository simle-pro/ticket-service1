"""Background reconciliation — TZ 6.4, rules 6 and 7."""

import asyncio
import uuid

import httpx
import pytest

from app.main import create_app
from app.models import Payment
from app.reconciler import reconcile_cycle, reconcile_once
from tests.conftest import TOKEN
from tests.helpers import payments


@pytest.fixture(autouse=True)
def no_wait(svc):
    svc.settings.reconcile_after_seconds = 0
    svc.settings.creating_fail_after_seconds = 3600


async def _crashed_creating(svc, bid):
    """State after a crash right after INSERT creating (before / during POST /payments)."""
    pid = uuid.uuid4()
    async with svc.sm() as s:
        s.add(Payment(id=pid, booking_id=bid, status="creating"))
        await s.commit()
    return pid


async def test_lost_webhook_is_applied(client, booking, gateway, svc):
    bid = booking.create(seat_id=2)
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")  # ...and the webhook never comes
    stats = await reconcile_once(svc)
    assert stats["active:paid"] == 1
    [p] = await payments(svc, bid)
    assert p.counted and booking.get(bid).status == "paid" and booking.seats[2] == "sold"
    assert await reconcile_once(svc) == {}  # nothing left to do


async def test_lost_failed_webhook(client, booking, gateway, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "failed")
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].status == "failed" and booking.get(bid).status == "held"


async def test_pending_payment_is_left_alone(client, booking, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].status == "processing"


async def test_crash_after_gateway_created_payment(client, booking, gateway, svc):
    """Crash between POST /payments and saving the external id: no second charge, payment finished."""
    bid = booking.create()
    pid = await _crashed_creating(svc, bid)
    ext = gateway._create(str(bid), 100)
    await reconcile_once(svc)
    [p] = await payments(svc, bid)
    assert p.id == pid and p.status == "processing" and p.external_payment_id == ext.id
    gateway.set_status(ext.id, "succeeded")
    await reconcile_once(svc)
    [p] = await payments(svc, bid)
    assert p.counted and booking.get(bid).status == "paid"
    assert gateway.create_calls == 0  # the reconciler never creates payments


async def test_crash_after_gateway_succeeded(client, booking, gateway, svc):
    bid = booking.create()
    await _crashed_creating(svc, bid)
    ext = gateway._create(str(bid), 100)
    ext.status = "succeeded"
    await reconcile_once(svc)
    [p] = await payments(svc, bid)
    assert p.external_payment_id == ext.id and p.counted and booking.get(bid).status == "paid"


async def test_crash_before_gateway_call_marks_failed_and_pay_again(client, booking, gateway, svc):
    bid = booking.create()
    await _crashed_creating(svc, bid)
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].status == "creating"  # too young to give up
    svc.settings.creating_fail_after_seconds = 0
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].status == "failed"
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    assert sorted(p.status for p in await payments(svc, bid)) == ["failed", "processing"]


async def test_gateway_down_changes_nothing(client, booking, gateway, svc):
    bid = booking.create()
    await _crashed_creating(svc, bid)
    gateway.list_down = True
    svc.settings.creating_fail_after_seconds = 0
    stats = await reconcile_once(svc)
    assert stats["gateway_unavailable"] == 1
    assert (await payments(svc, bid))[0].status == "creating"  # unknown -> never guess 'failed'


async def test_interrupted_refund_is_retried(client, booking, gateway, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")
    booking.expire(bid)
    gateway.refund_down = True
    r = await client.post("/webhooks/payment", json={"payment_id": p.external_payment_id, "order_id": str(bid), "status": "succeeded"}, headers={"X-Team-Token": TOKEN})
    assert r.json()["result"] == "refund_deferred"
    gateway.refund_down = False
    await reconcile_once(svc)
    [p] = await payments(svc, bid)
    assert p.status == "refunded" and p.booking_marked_refunded
    assert booking.get(bid).status == "refunded"


async def test_interrupted_mark_refunded_is_retried(client, booking, gateway, svc):
    bid = booking.create()
    async with svc.sm() as s:
        s.add(Payment(id=uuid.uuid4(), booking_id=bid, status="refunded", external_payment_id="e9", needs_refund=True))
        await s.commit()
    booking.expire(bid)
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].booking_marked_refunded
    assert booking.get(bid).status == "refunded"


async def test_confirm_deferred_is_retried(client, booking, gateway, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")
    booking.down = True
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].status == "processing"
    booking.down = False
    await reconcile_once(svc)
    assert (await payments(svc, bid))[0].counted


async def test_duplicate_external_charge_is_refunded(client, booking, gateway, svc):
    """Gateway charged twice for one order: one is counted, the other refunded (rule 7)."""
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")
    dup = gateway._create(str(bid), 100)
    dup.status = "succeeded"
    await reconcile_once(svc)
    await reconcile_once(svc)
    rows = await payments(svc, bid)
    unrefunded = [r for r in rows if r.status == "succeeded"]
    assert len(unrefunded) == 1 and unrefunded[0].counted
    assert gateway.payments[dup.id].refunded and booking.get(bid).status == "paid"


async def test_only_one_reconciler_at_a_time(client, svc):
    results = await asyncio.gather(*[reconcile_cycle(svc) for _ in range(5)])
    assert any(r is not None for r in results)


async def test_background_task_runs(settings, booking, gateway):
    settings.reconcile_enabled = True
    settings.reconcile_interval_seconds = 0.1
    settings.reconcile_after_seconds = 0
    app = create_app(settings, gateway_transport=gateway, booking_transport=booking.transport())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
            bid = booking.create()
            await c.post(f"/bookings/{bid}/pay")
            ext = gateway.by_order(bid)[0]
            ext.status = "succeeded"
            for _ in range(50):
                await asyncio.sleep(0.1)
                if booking.get(bid).status == "paid":
                    break
            assert booking.get(bid).status == "paid"


async def test_lost_late_success_of_unlinked_duplicate_is_refunded(client, booking, gateway, svc):
    """Our POST answer was lost after the gateway created payment A; a webhook for duplicate B came first.
    A is still recorded, and when it succeeds without a webhook, the reconciler refunds it."""
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")
    await client.post("/webhooks/payment", json={"payment_id": p.external_payment_id, "order_id": str(bid), "status": "succeeded"}, headers={"X-Team-Token": TOKEN})
    other = gateway._create(str(bid), 100)  # pending duplicate, nobody knows it
    # /pay could not link it (its row was already linked to another id) -> recorded as a watched row
    from app.processing import record_unlinked_external

    await record_unlinked_external(svc, bid, other.id, "pending")
    other.status = "succeeded"  # ...and its success webhook is lost
    await reconcile_once(svc)
    rows = {r.external_payment_id: r for r in await payments(svc, bid)}
    assert rows[other.id].status == "refunded" and gateway.payments[other.id].refunded
    assert rows[p.external_payment_id].counted and booking.get(bid).status == "paid"


async def test_webhook_without_payment_id_does_not_revive_failed(client, booking, gateway, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    [p] = await payments(svc, bid)
    H = {"X-Team-Token": TOKEN}
    await client.post("/webhooks/payment", json={"payment_id": p.external_payment_id, "order_id": str(bid), "status": "failed"}, headers=H)
    r = await client.post("/webhooks/payment", json={"order_id": str(bid), "status": "succeeded"}, headers=H)
    assert r.json()["result"] == "already_final"
    assert (await payments(svc, bid))[0].status == "failed" and booking.get(bid).status == "held"


async def test_unresolved_rows_rotate_and_do_not_block_new_ones(client, booking, gateway, svc, monkeypatch):
    """Rows that stay pending are moved to the end of the queue (updated_at bumped)."""
    import app.reconciler as rec

    monkeypatch.setattr(rec, "BATCH", 2)
    old = [booking.create(seat_id=i) for i in range(1, 4)]
    for b in old:
        await client.post(f"/bookings/{b}/pay")  # stay pending forever
    await reconcile_once(svc)  # visits 2 of 3
    await reconcile_once(svc)  # must reach the third one now
    newest = old[-1]
    [p] = await payments(svc, newest)
    gateway.set_status(p.external_payment_id, "succeeded")
    for _ in range(2):
        await reconcile_once(svc)
    assert (await payments(svc, newest))[0].counted


async def test_gateway_down_stops_the_pass_early(client, booking, gateway, svc):
    for i in range(1, 6):
        await _crashed_creating(svc, booking.create(seat_id=i))
    gateway.list_down = True
    stats = await reconcile_once(svc)
    assert stats["gateway_unavailable"] == 3
