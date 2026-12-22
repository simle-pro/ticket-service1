"""POST /bookings/{id}/pay — TZ 6.2, rule 4."""

import asyncio
import uuid

from tests.helpers import outgoing, payments


async def test_unknown_and_invalid_booking_404(client):
    assert (await client.post(f"/bookings/{uuid.uuid4()}/pay")).status_code == 404
    assert (await client.post("/bookings/not-a-uuid/pay")).status_code == 404


async def test_not_held_409(client, booking):
    expired = booking.create(seat_id=1)
    booking.expire(expired)
    assert (await client.post(f"/bookings/{expired}/pay")).status_code == 409
    paid = booking.create(seat_id=2)
    await client.app.state.svc.booking.confirm(paid, uuid.uuid4())
    assert (await client.post(f"/bookings/{paid}/pay")).status_code == 409


async def test_booking_service_down_is_not_5xx(client, booking, svc):
    bid = booking.create()
    booking.down = True
    r = await client.post(f"/bookings/{bid}/pay")
    assert r.status_code == 409
    assert await payments(svc) == []


async def test_happy_path_202_and_payment_processing(client, booking, gateway, svc):
    bid = booking.create(seat_id=15)
    r = await client.post(f"/bookings/{bid}/pay")
    assert r.status_code == 202
    assert r.json() == {
        "id": str(bid),
        "seat_id": 15,
        "status": "held",
        "expires_at": booking.get(bid).expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    [p] = await payments(svc)
    assert p.status == "processing" and p.external_payment_id == "ext-1" and not p.counted
    assert gateway.create_calls == 1
    targets = [(o.target, o.method) for o in await outgoing(svc)]
    assert ("booking", "GET") in targets and ("gateway", "POST") in targets


async def test_100_parallel_pay_create_one_payment(client, booking, gateway, svc):
    bid = booking.create()
    gateway.create_delay = 0.05  # keep the first payment 'in flight' while others arrive
    responses = await asyncio.gather(*[client.post(f"/bookings/{bid}/pay") for _ in range(100)])
    assert [r.status_code for r in responses] == [202] * 100
    assert len(await payments(svc, bid)) == 1
    assert gateway.create_calls == 1
    assert len(gateway.by_order(bid)) == 1


async def test_repeated_pay_while_processing_does_not_charge(client, booking, gateway, svc):
    bid = booking.create()
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    assert gateway.create_calls == 1
    assert len(await payments(svc)) == 1


async def test_lost_answer_is_found_by_get_not_by_second_post(client, booking, gateway, svc):
    bid = booking.create()
    gateway.fail_create = ["timeout_after"]  # gateway created the payment, the answer was lost
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    assert gateway.create_calls == 1
    [p] = await payments(svc)
    assert p.status == "processing" and p.external_payment_id == gateway.by_order(bid)[0].id


async def test_request_not_delivered_is_never_posted_twice(client, booking, gateway, svc):
    """Timeout and GET shows nothing: no second POST inside /pay (it could be a second charge)."""
    bid = booking.create()
    gateway.fail_create = ["timeout_before"]  # gateway never saw the request
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    assert gateway.create_calls == 1
    [p] = await payments(svc)
    assert p.status == "creating"  # the reconciler marks it failed after CREATING_FAIL_AFTER_SECONDS
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202  # still in progress: no new charge
    assert gateway.create_calls == 1


async def test_gateway_down_leaves_creating_and_no_5xx(client, booking, gateway, svc):
    bid = booking.create()
    gateway.fail_create = ["500"]
    gateway.list_down = True
    r = await client.post(f"/bookings/{bid}/pay")
    assert r.status_code == 202
    assert gateway.create_calls == 1  # no blind retry when we cannot check
    [p] = await payments(svc)
    assert p.status == "creating" and p.external_payment_id is None


async def test_gateway_rejects_payment_marks_failed_and_pay_again_works(client, booking, gateway, svc):
    bid = booking.create()
    gateway.fail_create = ["400"]
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    [p] = await payments(svc)
    assert p.status == "failed"
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    statuses = sorted(p.status for p in await payments(svc))
    assert statuses == ["failed", "processing"]


async def test_outgoing_log_has_no_token(client, booking, svc):
    bid = booking.create()
    await client.post(f"/bookings/{bid}/pay")
    for row in await outgoing(svc):
        assert "test-team-token" not in f"{row.url}{row.request_body}{row.response_body}"


async def test_pay_never_longer_than_30s(client, booking, gateway, svc):
    """External part is cut by the budget; the answer is still 202 and the row stays for the reconciler."""
    import time

    svc.settings.pay_external_budget_seconds = 0.5
    gateway.create_delay = 5
    bid = booking.create()
    t = time.monotonic()
    r = await client.post(f"/bookings/{bid}/pay")
    assert r.status_code == 202 and time.monotonic() - t < 2
    assert (await payments(svc, bid))[0].status == "creating"


async def test_whole_pay_request_has_one_deadline(client, booking, svc):
    """Even a hanging booking-service cannot make /pay longer than PAY_BUDGET_SECONDS; nothing is charged."""
    import time

    svc.settings.pay_budget_seconds = 0.3
    bid = booking.create()
    orig = svc.booking.get_booking

    async def slow(b):
        await asyncio.sleep(3)
        return await orig(b)

    svc.booking.get_booking = slow
    t = time.monotonic()
    r = await client.post(f"/bookings/{bid}/pay")
    assert r.status_code == 409 and time.monotonic() - t < 1.5
    assert await payments(svc) == []
