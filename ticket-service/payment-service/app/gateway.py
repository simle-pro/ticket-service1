"""Client of the external payment gateway (PAYMENT_URL).

  POST {PAYMENT_URL}/payments            {"order_id": booking_id, "amount": 100}
  GET  {PAYMENT_URL}/payments?order_id=  -> payments of the order
  POST {PAYMENT_URL}/refunds             {"payment_id": external_payment_id}

The exact response shape of the teacher's gateway is not fixed in the TZ, so parsing is tolerant:
the id is taken from "id" / "payment_id" / "external_payment_id", lists may be wrapped.
"""

from dataclasses import dataclass
from typing import Any

from app.http import LoggedClient, UpstreamUnavailable, json_or_none

SUCCEEDED = "succeeded"
FAILED = "failed"
PENDING = "pending"
REFUNDED = "refunded"

_SUCCESS_WORDS = {"succeeded", "success", "successful", "paid", "completed", "done"}
_FAIL_WORDS = {"failed", "fail", "failure", "declined", "rejected", "error", "canceled", "cancelled", "expired"}


def normalize_status(value: Any) -> str:
    """Map gateway words to succeeded / failed / refunded / pending. Anything unknown is 'pending' (not final)."""
    word = str(value or "").strip().lower()
    if word in ("refunded", "refund", "returned"):
        return REFUNDED
    if word in _SUCCESS_WORDS:
        return SUCCEEDED
    if word in _FAIL_WORDS:
        return FAILED
    return PENDING


def extract_payment_id(data: dict[str, Any]) -> str | None:
    for key in ("payment_id", "id", "external_payment_id"):
        value = data.get(key)
        if value not in (None, ""):
            return str(value)
    return None


@dataclass(frozen=True)
class ExternalPayment:
    id: str
    status: str  # normalized: succeeded / failed / pending
    order_id: str | None = None


class GatewayRejected(Exception):
    """The gateway answered with a definite 4xx: the request was understood and refused."""

    def __init__(self, status_code: int, body: str) -> None:
        super().__init__(f"gateway rejected request: HTTP {status_code}")
        self.status_code = status_code
        self.body = body


def _parse_payment(data: Any) -> ExternalPayment | None:
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("payment"), dict):
        data = data["payment"]
    pid = extract_payment_id(data)
    if pid is None:
        return None
    order = data.get("order_id")
    return ExternalPayment(id=pid, status=normalize_status(data.get("status")), order_id=str(order) if order else None)


class GatewayClient(LoggedClient):
    target = "gateway"

    def __init__(self, *args, amount: int = 100, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.amount = amount

    async def create_payment(self, order_id: str) -> ExternalPayment:
        resp = await self.request("POST", "/payments", json={"order_id": order_id, "amount": self.amount})
        if resp.status_code >= 400:
            if resp.status_code in (408, 409, 425, 429):  # outcome unknown / try later
                raise UpstreamUnavailable(f"POST /payments: HTTP {resp.status_code}")
            raise GatewayRejected(resp.status_code, resp.text)
        payment = _parse_payment(json_or_none(resp))
        if payment is None:  # 2xx without an id: we cannot know which payment was created
            raise UpstreamUnavailable("POST /payments: response without payment id")
        return payment

    async def list_payments(self, order_id: str) -> list[ExternalPayment]:
        """Payments of the order. Raises UpstreamUnavailable whenever the answer is not clearly understood:
        a false 'no payments' would lead to a second charge."""
        resp = await self.request("GET", "/payments", params={"order_id": order_id})
        data = json_or_none(resp)
        if resp.status_code >= 400:
            raise UpstreamUnavailable(f"GET /payments: HTTP {resp.status_code}")
        if isinstance(data, dict):
            for key in ("payments", "items", "results", "data"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                data = [data]  # a single payment object
        if not isinstance(data, list):
            raise UpstreamUnavailable("GET /payments: unexpected response")
        result = []
        for item in data:
            p = _parse_payment(item)
            if p is None:
                raise UpstreamUnavailable("GET /payments: item without payment id")
            if p.order_id is None or p.order_id == str(order_id):
                result.append(p)
        return result

    async def refund(self, external_payment_id: str) -> None:
        """Returns normally when the money is (or already was) refunded."""
        resp = await self.request("POST", "/refunds", json={"payment_id": external_payment_id})
        if resp.status_code < 300:
            return
        if resp.status_code == 409 and "refund" in resp.text.lower():
            return  # "already refunded": a repeated refund is a success for us
        # any other answer: money may still be taken -> keep needs_refund, the reconciler retries
        raise UpstreamUnavailable(f"POST /refunds: HTTP {resp.status_code}")
