import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

BUYER = "buyer"
ADMIN = "admin"
GUEST = "!guest"  # no valid password hash, cannot log in with a password


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(32), nullable=False)
    # lower-case copy: "Admin" and "admin" are the same account
    username_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default=BUYER)
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (CheckConstraint("role IN ('buyer','admin')", name="ck_users_role"),)


class UserBooking(Base):
    """Which user made which booking. The booking itself lives in booking-service."""

    __tablename__ = "user_bookings"

    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    seat_id: Mapped[int] = mapped_column(Integer, nullable=False)
    film_id: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (CheckConstraint("film_id BETWEEN 1 AND 4", name="ck_user_booking_film"),)


class CheckoutGrant(Base):
    __tablename__ = "checkout_grants"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    booking_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_bookings.booking_id", ondelete="CASCADE"), nullable=False, index=True
    )
    redeemed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class CancelJob(Base):
    """A cancel that is not finished yet: the booking may already be cancelled, but the money
    is not refunded (payment-service was down). Retried in the background until done."""

    __tablename__ = "cancel_jobs"

    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    # None: no time limit (admin)
    window_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def make_engine(url: str, pool_size: int = 10, max_overflow: int = 10) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        connect_args={"server_settings": {"timezone": "UTC"}},
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_schema(engine: AsyncEngine) -> None:
    # several workers may start at once: one creates the tables, the others wait
    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(71002)"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(
            "ALTER TABLE user_bookings ADD COLUMN IF NOT EXISTS film_id integer NOT NULL "
            "DEFAULT 1 CONSTRAINT ck_user_booking_film CHECK (film_id BETWEEN 1 AND 4)"
        ))
