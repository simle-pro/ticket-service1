"""The shared result handler (app/processing.py): used by webhook, /pay and the reconciler."""

import asyncio
import uuid

from app.models import Payment
from app.processing import handle_gateway_result
from tests.helpers import payments


async def _paying(client, booking, gateway, seat=1):
    bid = booking.create(seat_id=seat)
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    [p] = await payments(client.app.state.svc, bid)
    gateway.set_status(p.external_payment_id, "succeeded")
    return bid, p


def _confirms(booking):
    return [c for c in booking.calls if c[0] == "confirm"]


async def test_succeeded_confirms_booking(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway, seat=7)
    r = await handle_gateway_result(svc, booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    assert r == "paid"
    [p] = await payments(svc, bid)
    assert p.status == "succeeded" and p.counted and not p.needs_refund
    assert booking.get(bid).status == "paid" and booking.seats[7] == "sold"
    assert booking.get(bid).paid_payment_id == str(p.id)


async def test_duplicate_result_changes_nothing(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    args = dict(booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    assert await handle_gateway_result(svc, **args) == "paid"
    before = (await payments(svc, bid))[0]
    assert await handle_gateway_result(svc, **args) == "already_final"
    assert await handle_gateway_result(svc, **{**args, "status": "failed"}) == "already_final"
    after = (await payments(svc, bid))[0]
    assert (after.status, after.counted, after.updated_at) == (before.status, before.counted, before.updated_at)
    assert len(_confirms(booking)) == 1


async def test_parallel_duplicates_confirm_once(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    args = dict(booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    results = await asyncio.gather(*[handle_gateway_result(svc, **args) for _ in range(20)])
    assert sorted(set(results)) == ["already_final", "paid"] and results.count("paid") == 1
    assert len(_confirms(booking)) == 1
    assert [x.counted for x in await payments(svc, bid)] == [True]


async def test_failed_keeps_booking_held(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    assert await handle_gateway_result(svc, booking_id=bid, external_payment_id=p.external_payment_id, status="failed") == "failed"
    assert (await payments(svc, bid))[0].status == "failed"
    assert booking.get(bid).status == "held"
    assert _confirms(booking) == []


async def test_succeeded_after_expiry_is_refunded(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway, seat=3)
    booking.expire(bid)
    r = await handle_gateway_result(svc, booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    assert r == "refund_done"
    [p] = await payments(svc, bid)
    assert p.status == "refunded" and p.needs_refund and p.booking_marked_refunded and not p.counted
    assert gateway.payments[p.external_payment_id].refunded
    assert booking.get(bid).status == "refunded" and booking.seats[3] == "free"
    # duplicate after the refund: nothing, no second refund call
    assert await handle_gateway_result(svc, booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded") == "already_final"
    assert gateway.refund_calls == [p.external_payment_id]


async def test_booking_down_defers_then_finishes(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    args = dict(booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    booking.down = True
    assert await handle_gateway_result(svc, **args) == "confirm_deferred"
    assert (await payments(svc, bid))[0].status == "processing"
    booking.down = False
    assert await handle_gateway_result(svc, **args) == "paid"


async def test_refund_down_keeps_needs_refund_then_finishes(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    booking.expire(bid)
    gateway.refund_down = True
    args = dict(booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    assert await handle_gateway_result(svc, **args) == "refund_deferred"
    [row] = await payments(svc, bid)
    assert row.status == "succeeded" and row.needs_refund and not row.counted
    gateway.refund_down = False
    assert await handle_gateway_result(svc, **args) == "refund_done"
    assert (await payments(svc, bid))[0].status == "refunded"


async def test_result_before_external_id_saved(client, booking, gateway, svc):
    """Webhook arrives before /pay stored external_payment_id: matched by order_id."""
    bid = booking.create()
    async with svc.sm() as s:
        s.add(Payment(id=uuid.uuid4(), booking_id=bid, status="creating"))
        await s.commit()
    assert await handle_gateway_result(svc, booking_id=bid, external_payment_id="ext-early", status="succeeded") == "paid"
    [p] = await payments(svc, bid)
    assert p.external_payment_id == "ext-early" and p.counted


async def test_unknown_succeeded_payment_for_paid_booking_is_refunded(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    await handle_gateway_result(svc, booking_id=bid, external_payment_id=p.external_payment_id, status="succeeded")
    dup = gateway._create(str(bid), 100)  # a duplicate charge we never asked for
    dup.status = "succeeded"
    assert await handle_gateway_result(svc, booking_id=bid, external_payment_id=dup.id, status="succeeded") == "refund_done"
    rows = {r.external_payment_id: r for r in await payments(svc, bid)}
    assert rows[p.external_payment_id].counted and rows[dup.id].status == "refunded"
    assert booking.get(bid).status == "paid"  # mark-refunded does not touch a paid booking
    assert gateway.refund_calls == [dup.id]


async def test_unknown_failed_payment_is_recorded_as_failed(svc, booking):
    """Recorded (so a later success for it is not lost), but nothing else happens."""
    bid = booking.create()
    assert await handle_gateway_result(svc, booking_id=bid, external_payment_id="x", status="failed") == "already_final"
    [p] = await payments(svc)
    assert p.status == "failed" and p.external_payment_id == "x" and booking.get(bid).status == "held"


async def test_failed_then_late_success_is_handled(client, booking, gateway, svc):
    bid, p = await _paying(client, booking, gateway)
    args = dict(booking_id=bid, external_payment_id=p.external_payment_id)
    await handle_gateway_result(svc, **args, status="failed")
    assert await handle_gateway_result(svc, **args, status="succeeded") == "paid"
    assert (await payments(svc, bid))[0].counted
