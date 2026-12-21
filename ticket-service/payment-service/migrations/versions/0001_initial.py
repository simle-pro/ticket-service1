"""payments, webhook_log, outgoing_log

Revision ID: 0001
Revises:
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("external_payment_id", sa.String(128), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("counted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("needs_refund", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("booking_marked_refunded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("external_payment_id", name="payments_external_payment_id_key"),
        sa.CheckConstraint(
            "status IN ('creating','processing','succeeded','failed','refunded')", name="ck_payments_status"
        ),
        sa.CheckConstraint("NOT counted OR status = 'succeeded'", name="ck_payments_counted_succeeded"),
        sa.CheckConstraint("NOT (counted AND needs_refund)", name="ck_payments_counted_xor_refund"),
    )
    op.create_index(
        "uq_payments_active_per_booking",
        "payments",
        ["booking_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('creating','processing')"),
    )
    op.create_index(
        "uq_payments_counted_per_booking",
        "payments",
        ["booking_id"],
        unique=True,
        postgresql_where=sa.text("counted"),
    )
    op.create_index("ix_payments_booking_id", "payments", ["booking_id"])
    op.create_index("ix_payments_status_updated_at", "payments", ["status", "updated_at"])

    op.create_table(
        "webhook_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("remote_addr", sa.String(64), nullable=True),
        sa.Column("headers", postgresql.JSONB(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("token_ok", sa.Boolean(), nullable=True),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_webhook_log_received_at", "webhook_log", ["received_at"])

    op.create_table(
        "outgoing_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("target", sa.String(16), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("request_body", sa.Text(), nullable=True),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_body", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("target IN ('gateway','booking')", name="ck_outgoing_log_target"),
    )
    op.create_index("ix_outgoing_log_started_at", "outgoing_log", ["started_at"])


def downgrade() -> None:
    op.drop_table("outgoing_log")
    op.drop_table("webhook_log")
    op.drop_table("payments")
