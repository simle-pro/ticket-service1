import httpx
import pytest
from sqlalchemy import select

from app.gateway import GatewayRejected, normalize_status
from app.http import UpstreamUnavailable
from app.models import OutgoingLog


async def _logs(svc):
    async with svc.sm() as s:
        return (await s.scalars(select(OutgoingLog).order_by(OutgoingLog.id))).all()


async def test_create_payment_is_logged_without_token(svc, gateway):
    p = await svc.gateway.create_payment("order-1")
    assert p.id == "ext-1" and p.status == "pending"
    rows = await _logs(svc)
    assert len(rows) == 1
    row = rows[0]
    assert row.target == "gateway" and row.method == "POST"
    assert row.url.endswith("/payments")
    assert '"order_id": "order-1"' in row.request_body and '"amount": 100' in row.request_body
    assert row.response_status == 201 and row.finished_at is not None and row.duration_ms is not None
    assert row.started_at.tzinfo is not None  # timestamptz -> aware UTC
    assert "test-team-token" not in (row.request_body + row.response_body + row.url)


async def test_timeout_is_logged_and_raised(svc, gateway):
    gateway.fail_create = ["timeout_before"]
    with pytest.raises(UpstreamUnavailable):
        await svc.gateway.create_payment("o")
    row = (await _logs(svc))[0]
    assert row.response_status is None and "ReadTimeout" in row.error


async def test_500_is_unavailable_and_400_is_rejected(svc, gateway):
    gateway.fail_create = ["500", "400"]
    with pytest.raises(UpstreamUnavailable):
        await svc.gateway.create_payment("o")
    with pytest.raises(GatewayRejected):
        await svc.gateway.create_payment("o")
    assert [r.response_status for r in await _logs(svc)] == [500, 400]


async def test_list_and_refund(svc, gateway):
    p = await svc.gateway.create_payment("o-2")
    await svc.gateway.create_payment("other")
    items = await svc.gateway.list_payments("o-2")
    assert [i.id for i in items] == [p.id]
    with pytest.raises(UpstreamUnavailable):  # 409 "not succeeded" is NOT a successful refund
        await svc.gateway.refund(p.id)
    gateway.set_status(p.id, "succeeded")
    await svc.gateway.refund(p.id)
    await svc.gateway.refund(p.id)  # 409 already refunded is fine
    assert gateway.payments[p.id].refunded
    assert (await svc.gateway.list_payments("o-2"))[0].status == "refunded"
    gateway.list_down = True
    with pytest.raises(UpstreamUnavailable):
        await svc.gateway.list_payments("o-2")


async def test_real_timeout_is_enforced(settings):
    """A real socket that never answers must be cut by http_timeout_seconds."""
    import asyncio
    import time

    from app.gateway import GatewayClient

    async def silent(reader, writer):
        await asyncio.sleep(5)
        writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]

    class NoLog:
        def __call__(self):
            raise RuntimeError("no db")

    client = GatewayClient(f"http://127.0.0.1:{port}", "t", 0.5, NoLog())
    started = time.monotonic()
    with pytest.raises(UpstreamUnavailable):
        await client.create_payment("o")
    assert time.monotonic() - started < 2
    await client.aclose()
    server.close()


@pytest.mark.parametrize(
    "raw,expected",
    [("succeeded", "succeeded"), ("SUCCESS", "succeeded"), ("failed", "failed"), ("declined", "failed"),
     ("pending", "pending"), ("processing", "pending"), (None, "pending"), ("weird", "pending")],
)
def test_normalize_status(raw, expected):
    assert normalize_status(raw) == expected


@pytest.mark.parametrize(
    "status,body",
    [(404, {"detail": "Not Found"}), (200, {"weird": 1}), (200, [{"status": "pending"}]), (200, "text")],
)
async def test_list_payments_never_returns_false_empty(svc, status, body):
    """An answer we do not understand must not look like 'no payments' (that would allow a second charge)."""
    from app.gateway import GatewayClient

    def handler(request):
        return httpx.Response(status, json=body)

    client = GatewayClient("http://g", "t", 1, svc.sm, transport=httpx.MockTransport(handler))
    with pytest.raises(UpstreamUnavailable):
        await client.list_payments("o")
    await client.aclose()


async def test_list_payments_wrapped_and_empty(svc):
    from app.gateway import GatewayClient

    answers = iter([{"payments": [{"payment_id": "x", "status": "SUCCESS", "order_id": "o"}]}, []])

    def handler(request):
        return httpx.Response(200, json=next(answers))

    client = GatewayClient("http://g", "t", 1, svc.sm, transport=httpx.MockTransport(handler))
    assert [(p.id, p.status) for p in await client.list_payments("o")] == [("x", "succeeded")]
    assert await client.list_payments("o") == []
    await client.aclose()


def test_token_check():
    from app.security import token_ok

    assert token_ok("abc", "abc")
    assert not token_ok("abc", "abd")
    assert not token_ok("abc", None)
    assert not token_ok("", "")
    assert not token_ok("", None)
