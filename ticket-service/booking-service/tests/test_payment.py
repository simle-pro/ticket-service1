import httpx

from app.infrastructure.payment import HttpPayments


async def test_payment_reset_retries_busy_response():
    statuses = iter([409, 200])

    def reset(request):
        assert request.url.path == "/internal/reset"
        return httpx.Response(next(statuses))

    async with httpx.AsyncClient(
        base_url="http://payment-service:8000", transport=httpx.MockTransport(reset)
    ) as client:
        await HttpPayments(client).reset()
    assert list(statuses) == []
