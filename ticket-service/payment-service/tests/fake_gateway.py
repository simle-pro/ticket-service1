"""In-process fake of the teacher's external payment gateway (an httpx transport).

Behaviour can be switched per test:
  fail_create: list of actions for the next POST /payments calls:
      "timeout_before"  - request never reaches the gateway, client gets a timeout
      "timeout_after"   - gateway CREATES the payment, but the client gets a timeout (lost answer)
      "500"             - gateway answers 500 without creating anything
      "400"             - gateway rejects the payment
  list_down / refund_down: GET /payments or POST /refunds answer 500.
  auto_status: if set, new payments are created already in this status.
"""

import asyncio
import itertools
import json
from dataclasses import dataclass, field

import httpx


@dataclass
class ExtPayment:
    id: str
    order_id: str
    amount: int
    status: str = "pending"
    refunded: bool = False


@dataclass
class FakeGateway(httpx.AsyncBaseTransport):
    token: str
    payments: dict[str, ExtPayment] = field(default_factory=dict)
    refund_calls: list[str] = field(default_factory=list)
    create_calls: int = 0
    fail_create: list[str] = field(default_factory=list)
    list_down: bool = False
    refund_down: bool = False
    auto_status: str | None = None
    create_delay: float = 0.0
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    # --- helpers for tests -------------------------------------------------
    def by_order(self, order_id: str) -> list[ExtPayment]:
        return [p for p in self.payments.values() if p.order_id == str(order_id)]

    def set_status(self, ext_id: str, status: str) -> None:
        self.payments[ext_id].status = status

    def _create(self, order_id: str, amount: int) -> ExtPayment:
        p = ExtPayment(id=f"ext-{next(self._ids)}", order_id=order_id, amount=amount)
        if self.auto_status:
            p.status = self.auto_status
        self.payments[p.id] = p
        return p

    @staticmethod
    def _json(status: int, data) -> httpx.Response:
        return httpx.Response(status, json=data)

    @staticmethod
    def _dump(p: ExtPayment) -> dict:
        return {"id": p.id, "order_id": p.order_id, "amount": p.amount, "status": "refunded" if p.refunded else p.status}

    # --- transport ----------------------------------------------------------
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("x-team-token") != self.token:
            return self._json(401, {"detail": "bad token"})
        path = request.url.path
        if request.method == "POST" and path == "/payments":
            self.create_calls += 1
            if self.create_delay:
                await asyncio.sleep(self.create_delay)
            action = self.fail_create.pop(0) if self.fail_create else None
            body = json.loads(request.content)
            if action == "timeout_before":
                raise httpx.ReadTimeout("fake timeout", request=request)
            if action == "500":
                return self._json(500, {"detail": "boom"})
            if action == "400":
                return self._json(400, {"detail": "rejected"})
            p = self._create(str(body["order_id"]), int(body["amount"]))
            if action == "timeout_after":
                raise httpx.ReadTimeout("fake timeout after create", request=request)
            return self._json(201, self._dump(p))
        if request.method == "GET" and path == "/payments":
            if self.list_down:
                return self._json(500, {"detail": "down"})
            order_id = request.url.params.get("order_id")
            return self._json(200, [self._dump(p) for p in self.by_order(order_id)])
        if request.method == "POST" and path == "/refunds":
            body = json.loads(request.content)
            pid = body.get("payment_id")
            self.refund_calls.append(pid)
            if self.refund_down:
                return self._json(500, {"detail": "down"})
            p = self.payments.get(pid)
            if p is None:
                return self._json(404, {"detail": "unknown payment"})
            if p.refunded:
                return self._json(409, {"detail": "already refunded"})
            if p.status != "succeeded":
                return self._json(409, {"detail": "payment is not succeeded"})
            p.refunded = True
            return self._json(200, {"payment_id": pid, "status": "refunded"})
        return self._json(404, {"detail": "not found"})
