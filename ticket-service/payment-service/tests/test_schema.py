import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import Base


async def test_migration_matches_models(client):
    async with client.app.state.engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'payments'")
        )
        idx = {r[0]: r[1] for r in rows}
    for name in (
        "uq_payments_active_per_booking",
        "uq_payments_counted_per_booking",
        "uq_payments_wallet_per_booking",
        "ix_payments_booking_id",
        "ix_payments_status_updated_at",
        "payments_external_payment_id_key",
    ):
        assert name in idx, name
    assert "WHERE" in idx["uq_payments_active_per_booking"]
    assert set(Base.metadata.tables) == {"payments", "webhook_log", "outgoing_log", "demo_top_ups", "demo_wallets"}


async def _insert(conn, booking_id, status, counted=False, ext=None):
    await conn.execute(
        text(
            "INSERT INTO payments (id, booking_id, status, counted, external_payment_id) "
            "VALUES (:id, :b, :s, :c, :e)"
        ),
        {"id": uuid.uuid4(), "b": booking_id, "s": status, "c": counted, "e": ext},
    )


async def test_only_one_active_payment_per_booking(client):
    b = uuid.uuid4()
    async with client.app.state.engine.connect() as conn:
        await _insert(conn, b, "creating")
        await conn.commit()
        with pytest.raises(IntegrityError):
            await _insert(conn, b, "processing")
        await conn.rollback()
        # failed / refunded payments do not block a new attempt
        await conn.execute(text("UPDATE payments SET status='failed' WHERE booking_id=:b"), {"b": b})
        await _insert(conn, b, "creating")
        await conn.commit()


async def test_only_one_counted_payment_per_booking(client):
    b = uuid.uuid4()
    async with client.app.state.engine.connect() as conn:
        await _insert(conn, b, "succeeded", counted=True, ext="e1")
        await conn.commit()
        with pytest.raises(IntegrityError):
            await _insert(conn, b, "succeeded", counted=True, ext="e2")
        await conn.rollback()


async def test_status_check_and_counted_only_for_succeeded(client):
    async with client.app.state.engine.connect() as conn:
        with pytest.raises(IntegrityError):
            await _insert(conn, uuid.uuid4(), "paid")
        await conn.rollback()
        with pytest.raises(IntegrityError):
            await _insert(conn, uuid.uuid4(), "refunded", counted=True)
        await conn.rollback()


async def test_external_payment_id_unique(client):
    async with client.app.state.engine.connect() as conn:
        await _insert(conn, uuid.uuid4(), "failed", ext="dup")
        await conn.commit()
        with pytest.raises(IntegrityError):
            await _insert(conn, uuid.uuid4(), "failed", ext="dup")
        await conn.rollback()
