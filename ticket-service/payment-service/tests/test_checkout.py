import asyncio
import uuid

import pytest

from app.reconciler import reconcile_once
from tests.conftest import TOKEN
from tests.helpers import outgoing, payments

TEAM = {"X-Team-Token": TOKEN}
CODE = "0429178643"
USER = str(uuid.uuid4())
BODY = {"code": CODE, "user_id": USER}
WALLET = f"/internal/wallets/{USER}"


@pytest.fixture
def protected(booking):
    bid = booking.create(hold_seconds=600)
    booking.get(bid).payment_code = CODE
    return bid


@pytest.mark.parametrize("code", [None, 429178643, "042917", "042917864", "04291786431", "０４２９１７８６４３", "042917864a", "9892164321"])
async def test_invalid_code_cannot_start_payment(protected, code, client, svc, gateway):
    response = await client.post(f"/bookings/{protected}/pay", headers=TEAM, json={"code": code})
    assert response.status_code == 403
    assert await payments(svc) == []
    assert gateway.create_calls == 0


async def test_only_trusted_owner_service_can_submit_code(protected, client, svc, gateway):
    path = f"/bookings/{protected}/pay"
    for headers in ({}, {"X-Team-Token": "wrong"}):
        response = await client.post(path, headers=headers, json=BODY)
        assert response.status_code == 401
    assert (await client.post(path, headers=TEAM)).status_code == 403
    assert await payments(svc) == []
    assert gateway.create_calls == 0


async def test_locked_and_expired_codes_do_not_charge(protected, client, booking, svc, gateway):
    path = f"/bookings/{protected}/pay"
    booking.get(protected).locked = True
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 429
    booking.expire(protected)
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 409
    assert await payments(svc) == []
    assert gateway.create_calls == 0


async def test_code_is_not_logged_or_forwarded_to_the_gateway(protected, client, svc, gateway):
    url = f"/bookings/{protected}/pay"
    assert (await client.post(url, headers=TEAM, json={"code": "9892164321"})).status_code == 403
    response = await client.post(url, headers=TEAM, json=BODY)
    assert response.status_code == 202
    assert CODE not in response.text and "requires_code" not in response.json()
    assert gateway.create_calls == 1
    logs = await outgoing(svc)
    verifications = [log for log in logs if log.url.endswith("/verify-code")]
    assert sorted(item.response_status for item in verifications) == [200, 403]
    assert all(item.request_body is item.response_body is None for item in verifications)
    assert all("code" not in item.request_body for item in logs if item.target == "gateway")


async def test_demo_checkout_and_refund_never_contact_gateway(protected, client, svc, gateway, booking):
    svc.settings.payment_url = ""
    svc.settings.payment_demo = True
    status = f"/internal/bookings/{protected}/payment-status"
    assert (await client.get(status)).status_code == 401
    assert (await client.get(status, headers=TEAM)).json() == {"is_demo": True, "payment_status": None, "receipt": None}
    wallet = (await client.get(WALLET, headers=TEAM)).json()
    assert wallet["balance"] == 500
    pay = f"/bookings/{protected}/pay"
    assert (await client.post(pay, headers=TEAM, json=BODY)).status_code == 202
    assert booking.get(protected).status == "paid"
    assert (await client.post(pay, headers=TEAM, json=BODY)).status_code == 409
    [payment] = await payments(svc)
    assert payment.counted and payment.is_demo and payment.status == "succeeded"
    svc.settings.payment_url = "http://gateway.fake"
    svc.settings.payment_amount = 150
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 400
    assert (await client.get(status, headers=TEAM)).json() == {
        "is_demo": True, "payment_status": "succeeded", "receipt": {
            "payment_id": str(payment.id), "booking_id": str(protected), "amount": 100, "currency": "TJS",
            "last4": wallet["last4"], "paid_at": payment.created_at.isoformat().replace("+00:00", "Z"),
        },
    }
    booking.get(protected).status = "cancelled"
    refund = f"/internal/bookings/{protected}/refund"
    results = await asyncio.gather(*(
        client.post(refund, headers=TEAM, json={"payment_id": str(payment.id)}) for _ in range(8)
    ))
    assert all(response.json()["result"] == "refunded" for response in results)
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 500
    assert booking.get(protected).status == "refunded"
    assert (await client.get(status, headers=TEAM)).json()["payment_status"] == "refunded"
    assert not gateway.create_calls and not gateway.refund_calls
    assert all(item.target == "booking" for item in await outgoing(svc))


async def test_demo_confirm_resumes_after_interrupted_checkout(protected, client, svc, gateway, booking, monkeypatch):
    async def interrupted(*args):
        raise TimeoutError

    svc.settings.payment_url = ""
    svc.settings.payment_demo = True
    svc.settings.reconcile_after_seconds = 0
    monkeypatch.setattr("app.routes.pay.advance", interrupted)
    res = await client.post(f"/bookings/{protected}/pay", headers=TEAM, json=BODY)
    assert res.status_code == 202
    [payment] = await payments(svc)
    assert payment.is_demo and not payment.counted
    assert booking.get(protected).status == "held"
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 400
    pending = (await client.get(f"/internal/bookings/{protected}/payment-status", headers=TEAM)).json()
    assert pending["payment_status"] == "processing" and pending["receipt"] is None
    await reconcile_once(svc)
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 400
    assert booking.get(protected).status == "paid"
    assert (await payments(svc))[0].counted
    assert gateway.create_calls == 0


async def test_no_gateway_or_demo_means_unavailable(protected, client, svc):
    svc.settings.payment_url = ""
    svc.settings.payment_demo = False
    path = f"/bookings/{protected}/pay"
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 409
    assert await payments(svc) == []


async def test_real_gateway_retry_reports_latest_status(protected, client, svc, gateway):
    gateway.fail_create = ["400"]
    path = f"/bookings/{protected}/pay"
    status = f"/internal/bookings/{protected}/payment-status"
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 202
    assert (await client.get(status, headers=TEAM)).json() == {"is_demo": False, "payment_status": "failed", "receipt": None}
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 202
    assert (await client.get(status, headers=TEAM)).json()["payment_status"] == "processing"
    assert gateway.create_calls == 2


async def test_stale_held_snapshot_cannot_charge_twice(client, booking, svc, gateway, monkeypatch):
    bid = booking.create()
    gateway.auto_status = "succeeded"
    ready = asyncio.Event()
    resume = asyncio.Event()
    get_booking = svc.booking.get_booking

    async def delayed_read(booking_id):
        snapshot = await get_booking(booking_id)
        if not ready.is_set():
            ready.set()
            await asyncio.wait_for(resume.wait(), timeout=5)
        return snapshot

    monkeypatch.setattr(svc.booking, "get_booking", delayed_read)
    path = f"/bookings/{bid}/pay"
    slow = asyncio.create_task(client.post(path))
    await asyncio.wait_for(ready.wait(), timeout=5)
    assert (await client.post(path)).status_code == 202
    assert booking.get(bid).status == "paid"
    resume.set()
    assert (await slow).status_code == 202
    assert gateway.create_calls == 1
    assert gateway.refund_calls == []
    [payment] = await payments(svc, bid)
    assert payment.counted


async def test_demo_payment_requires_code_and_wallet_even_with_gateway_url(client, svc, protected, booking, gateway):
    svc.settings.payment_demo = True
    path = f"/bookings/{protected}/pay"
    assert (await client.post(path, json=BODY)).status_code == 401
    assert (await client.post(path, headers=TEAM, json={"code": CODE})).status_code == 403
    assert (await client.post(path, headers=TEAM, json={**BODY, "code": "0000000000"})).status_code == 403
    legacy = booking.create(seat_id=2)
    assert (await client.post(f"/bookings/{legacy}/pay", headers=TEAM, json=BODY)).status_code == 403
    hook = {"payment_id": "fake", "order_id": str(protected), "status": "succeeded"}
    assert (await client.post("/webhooks/payment", headers=TEAM, json=hook)).status_code == 409
    assert await payments(svc) == []
    assert (await client.post(path, headers=TEAM, json=BODY)).status_code == 202
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 400
    assert not gateway.create_calls


async def test_top_ups_are_private_and_idempotent(client, svc):
    assert (await client.get(WALLET, headers=TEAM)).status_code == 404
    svc.settings.payment_demo = True
    assert (await client.get(WALLET)).status_code == 401
    credit = {"amount": 75, "request_id": str(uuid.uuid4())}
    path = WALLET + "/top-up"
    assert (await client.post(path, json=credit)).status_code == 401
    for amount in [True, "123", 0, -1, 1.1, 10_001]:
        assert (await client.post(path, headers=TEAM, json={**credit, "amount": amount})).status_code == 422
    results = await asyncio.gather(*(client.post(path, headers=TEAM, json=credit) for _ in range(10)))
    wallet = results[0].json()
    assert all(response.json() == wallet for response in results)
    assert wallet["balance"] == 575 and wallet["amount"] == 100
    assert wallet["currency"] == "TJS" and wallet["is_demo"]
    assert len(wallet["last4"]) == 4 and wallet["last4"].isdigit()
    assert (await client.post(path, headers=TEAM, json={**credit, "amount": 76})).status_code == 409
    assert (await client.get(WALLET, headers=TEAM)).json() == wallet
    other = (await client.get(f"/internal/wallets/{uuid.uuid4()}", headers=TEAM)).json()
    assert other["balance"] == 500


async def test_concurrent_checkout_retries_charge_once(client, svc, protected, gateway):
    svc.settings.payment_demo = True
    path = f"/bookings/{protected}/pay"
    results = await asyncio.gather(*(client.post(path, headers=TEAM, json=BODY) for _ in range(30)))
    assert all(r.status_code in (202, 409) for r in results)
    [payment] = await payments(svc)
    assert payment.counted and payment.wallet_id == uuid.UUID(USER)
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 400
    assert not gateway.create_calls


async def test_parallel_bookings_cannot_overdraw_and_top_up_allows_retry(client, svc, booking, gateway):
    svc.settings.payment_demo = True
    svc.settings.payment_amount = 300
    bids = [booking.create(seat_id=seat) for seat in (1, 2)]
    for bid in bids:
        booking.get(bid).payment_code = CODE
    results = await asyncio.gather(*(client.post(f"/bookings/{bid}/pay", headers=TEAM, json=BODY) for bid in bids))
    assert sorted(r.status_code for r in results) == [202, 402]
    assert len(await payments(svc)) == 1
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 200
    credit = {"amount": 100, "request_id": str(uuid.uuid4())}
    assert (await client.post(WALLET + "/top-up", headers=TEAM, json=credit)).json()["balance"] == 300
    retry = next(bid for bid in bids if booking.get(bid).status == "held")
    assert (await client.post(f"/bookings/{retry}/pay", headers=TEAM, json=BODY)).status_code == 202
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 0
    assert len(await payments(svc)) == 2
    assert not gateway.create_calls


async def test_expired_after_debit_is_refunded_once(client, svc, booking, protected, monkeypatch):
    svc.settings.payment_demo = True
    confirm = svc.booking.confirm

    async def expire_before_confirm(booking_id, payment_id):
        booking.expire(booking_id)
        return await confirm(booking_id, payment_id)

    monkeypatch.setattr(svc.booking, "confirm", expire_before_confirm)
    assert (await client.post(f"/bookings/{protected}/pay", headers=TEAM, json=BODY)).status_code == 202
    [payment] = await payments(svc)
    assert payment.status == "refunded" and not payment.counted
    assert (await client.get(WALLET, headers=TEAM)).json()["balance"] == 500


async def test_demo_reconciler_never_contacts_a_previously_configured_gateway(client, svc, booking, gateway):
    bid = booking.create()
    assert (await client.post(f"/bookings/{bid}/pay")).status_code == 202
    [payment] = await payments(svc)
    gateway.set_status(payment.external_payment_id, "succeeded")
    svc.settings.payment_demo = True
    svc.settings.reconcile_after_seconds = 0
    before = len(await outgoing(svc))
    assert await reconcile_once(svc) == {}
    assert len(await outgoing(svc)) == before
    assert booking.get(bid).status == "held"
