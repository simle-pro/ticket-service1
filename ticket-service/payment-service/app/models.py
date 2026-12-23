"""Tables of payment_db (described in docs/DB.md)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# payment statuses
CREATING = "creating"      # row inserted, external POST /payments not confirmed yet
PROCESSING = "processing"  # external payment exists, waiting for its result
SUCCEEDED = "succeeded"    # money taken
FAILED = "failed"          # money not taken, booking stays held, /pay may be called again
REFUNDED = "refunded"      # money returned
ACTIVE_STATUSES = (CREATING, PROCESSING)
ALL_STATUSES = (CREATING, PROCESSING, SUCCEEDED, FAILED, REFUNDED)


class Base(DeclarativeBase):
    pass


class DemoWallet(Base):
    __tablename__ = "demo_wallets"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    last4: Mapped[str] = mapped_column(String(4), nullable=False)
    balance: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("500"))

    __table_args__ = (CheckConstraint("balance >= 0", name="ck_demo_wallet_balance"),)


class DemoTopUp(Base):
    __tablename__ = "demo_top_ups"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("demo_wallets.user_id"), primary_key=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (CheckConstraint("amount BETWEEN 1 AND 10000", name="ck_demo_top_up_amount"),)


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    external_payment_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=CREATING)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("demo_wallets.user_id"))
    amount: Mapped[int | None] = mapped_column(Integer)
    # money of this payment is counted for the booking (booking-service confirmed it as paid)
    counted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # succeeded, but booking-service answered refund_required: money must be returned
    needs_refund: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # refunded and booking-service was told via /mark-refunded
    booking_marked_refunded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('creating','processing','succeeded','failed','refunded')", name="ck_payments_status"
        ),
        CheckConstraint("NOT counted OR status = 'succeeded'", name="ck_payments_counted_succeeded"),
        CheckConstraint("NOT (counted AND needs_refund)", name="ck_payments_counted_xor_refund"),
        CheckConstraint(
            "wallet_id IS NULL OR (is_demo AND amount IS NOT NULL AND amount > 0)",
            name="ck_payments_wallet_amount",
        ),
        Index(
            "uq_payments_wallet_per_booking", "booking_id", unique=True,
            postgresql_where=text("wallet_id IS NOT NULL"),
        ),
        # Rule 4: at most one payment in progress per booking -> a second /pay cannot charge again
        Index(
            "uq_payments_active_per_booking",
            "booking_id",
            unique=True,
            postgresql_where=text("status IN ('creating','processing')"),
        ),
        # Rule 7: at most one counted payment per booking
        Index("uq_payments_counted_per_booking", "booking_id", unique=True, postgresql_where=text("counted")),
        Index("ix_payments_booking_id", "booking_id"),
        Index("ix_payments_status_updated_at", "status", "updated_at"),
    )


class WebhookLog(Base):
    __tablename__ = "webhook_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    remote_addr: Mapped[str | None] = mapped_column(String(64))
    headers: Mapped[dict] = mapped_column(JSONB, nullable=False)  # without X-Team-Token
    body: Mapped[str] = mapped_column(Text, nullable=False)  # raw body as received
    token_ok: Mapped[bool | None] = mapped_column(Boolean)
    response_status: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_webhook_log_received_at", "received_at"),)


class OutgoingLog(Base):
    __tablename__ = "outgoing_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target: Mapped[str] = mapped_column(String(16), nullable=False)  # 'gateway' | 'booking'
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    request_body: Mapped[str | None] = mapped_column(Text)
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("target IN ('gateway','booking')", name="ck_outgoing_log_target"),
        Index("ix_outgoing_log_started_at", "started_at"),
    )
