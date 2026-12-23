import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.db import set_lock_timeout
from app.models import DemoTopUp, DemoWallet
from app.security import token_ok
from app.services import Services
from app.wallet import wallet_for_update

router = APIRouter(prefix="/internal/wallets")


class TopUp(BaseModel):
    amount: int = Field(strict=True, ge=1, le=10_000)
    request_id: uuid.UUID


async def _wallet(request: Request, user_id: uuid.UUID, credit: TopUp | None = None) -> dict:
    svc: Services = request.app.state.svc
    if not token_ok(svc.settings.team_token, request.headers.get("x-team-token")):
        raise HTTPException(401, "invalid token")
    if not svc.settings.demo_enabled:
        raise HTTPException(404, "Демокарта недоступна")
    try:
        async with svc.sm() as session, session.begin():
            await set_lock_timeout(session, svc.settings.lock_timeout_ms)
            wallet = None if credit else await session.get(DemoWallet, user_id)
            if wallet is None:
                wallet = await wallet_for_update(session, user_id)
            if credit:
                previous = await session.get(DemoTopUp, (user_id, credit.request_id))
                if previous is None:
                    session.add(DemoTopUp(user_id=user_id, request_id=credit.request_id, amount=credit.amount))
                    wallet.balance += credit.amount
                elif previous.amount != credit.amount:
                    raise HTTPException(409, "Запрос уже использован для другой суммы")
        return {
            "balance": wallet.balance, "last4": wallet.last4, "amount": svc.settings.payment_amount,
            "currency": "TJS", "is_demo": True,
        }
    except SQLAlchemyError:
        raise HTTPException(503, "Демокарта временно недоступна") from None


@router.get("/{user_id}")
async def wallet(user_id: uuid.UUID, request: Request) -> dict:
    return await _wallet(request, user_id)


@router.post("/{user_id}/top-up")
async def top_up(user_id: uuid.UUID, body: TopUp, request: Request) -> dict:
    return await _wallet(request, user_id, body)
