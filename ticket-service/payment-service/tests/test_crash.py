"""Real crash test (TZ 6.6): the app runs as a separate uvicorn process and is killed with SIGKILL
while the gateway is slow. After a restart the reconciler must finish everything without a second charge."""

import asyncio
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import httpx
import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import ROOT, TEST_DB, TOKEN
from tests.fake_gateway import FakeGateway
from tests.mock_booking import MockBooking

N_BOOKINGS = 6
PARALLEL_PER_BOOKING = 3


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ThreadServer:
    """A real uvicorn server running in a background thread (own event loop)."""

    def __init__(self, app, port: int) -> None:
        cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off")
        self.server = uvicorn.Server(cfg)
        self.server.install_signal_handlers = lambda: None  # not the main thread
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            assert time.monotonic() < deadline, "helper server did not start"
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=10)


def gateway_asgi(gw: FakeGateway):
    """Expose the in-process FakeGateway behaviour over real HTTP."""

    async def app(scope, receive, send):
        assert scope["type"] == "http"
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        url = f"http://gw{scope['path']}"
        if scope["query_string"]:
            url += "?" + scope["query_string"].decode()
        headers = [(k.decode(), v.decode()) for k, v in scope["headers"]]
        resp = await gw.handle_async_request(httpx.Request(scope["method"], url, headers=headers, content=body))
        payload = resp.content if resp.is_closed else await resp.aread()
        await send({"type": "http.response.start", "status": resp.status_code,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": payload})

    return app


class AppProcess:
    def __init__(self, port: int, booking_url: str, gateway_url: str) -> None:
        self.port = port
        self.env = {
            **os.environ,
            "TEAM_TOKEN": TOKEN,
            "PAYMENT_DATABASE_URL": TEST_DB,
            "BOOKING_SERVICE_URL": booking_url,
            "PAYMENT_URL": gateway_url,
            "RECONCILE_AFTER_SECONDS": "1",
            "RECONCILE_INTERVAL_SECONDS": "0.5",
            "CREATING_FAIL_AFTER_SECONDS": "4",
            "DB_POOL_SIZE": "5",
            "DB_MAX_OVERFLOW": "5",
        }
        self.proc: subprocess.Popen | None = None

    async def start(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port),
             "--log-level", "warning"],
            cwd=str(ROOT), env=self.env,
        )
        deadline = time.monotonic() + 20
        async with httpx.AsyncClient() as c:
            while time.monotonic() < deadline:
                assert self.proc.poll() is None, "app process died on start"
                try:
                    if (await c.get(f"http://127.0.0.1:{self.port}/health", timeout=1)).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.2)
        raise AssertionError("app did not become healthy")

    def kill(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGKILL)
            self.proc.wait(timeout=10)

    stop = kill


async def _rows(engine, sql: str, **params):
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).all()


async def test_sigkill_during_pay_then_reconciler_finishes_without_second_charge():
    booking = MockBooking(TOKEN)
    gw = FakeGateway(token=TOKEN)
    gw.create_delay = 3.0  # slow gateway: /pay requests are 'in flight' when the app is killed
    bport, gport, aport = free_port(), free_port(), free_port()
    engine = create_async_engine(TEST_DB)
    app_proc = AppProcess(aport, f"http://127.0.0.1:{bport}", f"http://127.0.0.1:{gport}")
    try:
        with ThreadServer(booking.app, bport), ThreadServer(gateway_asgi(gw), gport):
            bids = [booking.create(seat_id=i + 1, hold_seconds=600) for i in range(N_BOOKINGS)]
            await app_proc.start()

            async def pay(bid):
                try:
                    async with httpx.AsyncClient(timeout=15) as c:
                        return (await c.post(f"http://127.0.0.1:{aport}/bookings/{bid}/pay")).status_code
                except httpx.HTTPError:
                    return None  # connection lost because of the kill

            tasks = [asyncio.create_task(pay(b)) for b in bids for _ in range(PARALLEL_PER_BOOKING)]
            # wait until every booking has an active payment row AND the gateway has accepted every POST
            # (still answering slowly), i.e. the app is mid-/pay with money already being taken
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                rows = await _rows(engine, "SELECT count(*) FROM payments WHERE status='creating'")
                if rows[0][0] == N_BOOKINGS and gw.create_calls == N_BOOKINGS:
                    break
                await asyncio.sleep(0.1)
            app_proc.kill()
            results = await asyncio.gather(*tasks)
            assert None in results, "kill happened too late, nothing was in flight"

            # the slow gateway finishes the charges it already accepted; no webhooks are delivered
            deadline = time.monotonic() + 10
            while len(gw.payments) < N_BOOKINGS and time.monotonic() < deadline:
                await asyncio.sleep(0.2)
            assert {p.order_id for p in gw.payments.values()} == {str(b) for b in bids}
            for p in gw.payments.values():
                p.status = "succeeded"
            gw.create_delay = 0
            charged_before_restart = len(gw.payments)
            stuck = await _rows(engine, "SELECT count(*) FROM payments WHERE status IN ('creating','processing')")
            assert stuck[0][0] > 0, "crash left nothing to reconcile"

            await app_proc.start()
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                left = await _rows(
                    engine,
                    "SELECT count(*) FROM payments WHERE status IN ('creating','processing') "
                    "OR (status='succeeded' AND NOT counted)",
                )
                if left[0][0] == 0 and all(booking.get(b).status == "paid" for b in bids):
                    break
                await asyncio.sleep(0.3)

            rows = await _rows(engine, "SELECT booking_id::text, status, counted, needs_refund FROM payments")
            for bid in bids:
                mine = [r for r in rows if r[0] == str(bid)]
                counted = [r for r in mine if r[1] == "succeeded" and r[2]]
                assert len(counted) == 1, f"{bid}: {mine}"
                assert booking.get(bid).status == "paid"
                assert not [r for r in mine if r[1] == "succeeded" and not r[2]]
                assert len(gw.by_order(bid)) == 1  # no second charge
            assert not [r for r in rows if r[1] in ("creating", "processing")]
            assert gw.create_calls == N_BOOKINGS == charged_before_restart
            assert gw.refund_calls == []
    finally:
        app_proc.kill()
        await engine.dispose()
