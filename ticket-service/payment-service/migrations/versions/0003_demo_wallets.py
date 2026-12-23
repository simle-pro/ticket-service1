"""Demo card balances, idempotent top-ups, and the amount actually debited."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "demo_wallets",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("balance", sa.BigInteger(), nullable=False, server_default=sa.text("500")),
        sa.CheckConstraint("balance >= 0", name="ck_demo_wallet_balance"),
    )
    op.create_table(
        "demo_top_ups",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("demo_wallets.user_id"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount BETWEEN 1 AND 10000", name="ck_demo_top_up_amount"),
    )
    op.add_column("payments", sa.Column("wallet_id", sa.Uuid(), sa.ForeignKey("demo_wallets.user_id")))
    op.add_column("payments", sa.Column("amount", sa.Integer()))
    op.create_check_constraint(
        "ck_payments_wallet_amount", "payments",
        "wallet_id IS NULL OR (is_demo AND amount IS NOT NULL AND amount > 0)",
    )
    op.create_index(
        "uq_payments_wallet_per_booking", "payments", ["booking_id"], unique=True,
        postgresql_where=sa.text("wallet_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_payments_wallet_per_booking", table_name="payments")
    op.drop_constraint("ck_payments_wallet_amount", "payments", type_="check")
    op.drop_column("payments", "amount")
    op.drop_column("payments", "wallet_id")
    op.drop_table("demo_top_ups")
    op.drop_table("demo_wallets")
