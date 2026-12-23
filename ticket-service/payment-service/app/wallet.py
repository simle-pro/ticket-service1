"""Balances are whole demo somoni. Only auth-service supplies the owner UUID."""

import secrets
import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DemoWallet


async def wallet_for_update(session: AsyncSession, user_id: uuid.UUID) -> DemoWallet:
    """Create on first access, then serialize debits, credits and top-up retries per owner."""
    await session.execute(
        insert(DemoWallet)
        .values(user_id=user_id, last4=f"{secrets.randbelow(10000):04d}")
        .on_conflict_do_nothing(index_elements=[DemoWallet.user_id])
    )
    wallet = await session.get(DemoWallet, user_id, with_for_update=True)
    assert wallet is not None
    return wallet
