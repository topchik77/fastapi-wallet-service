"""Create wallet service tables.

Revision ID: 20260721_0001
Revises:
Create Date: 2026-07-21
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20260721_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wallets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "balance", sa.Numeric(precision=20, scale=2), server_default="0.00", nullable=False
        ),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("balance >= 0", name="ck_wallets_balance_nonnegative"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "idempotency_records",
        sa.Column("key", sa.String(length=255), nullable=False),
        sa.Column("operation_type", sa.String(length=50), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "operations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("amount", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("from_wallet_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("to_wallet_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("amount > 0", name="ck_operations_amount_positive"),
        sa.CheckConstraint("type IN ('deposit', 'transfer')", name="ck_operations_type"),
        sa.CheckConstraint(
            "(type = 'deposit' AND from_wallet_id IS NULL AND to_wallet_id IS NOT NULL) "
            "OR (type = 'transfer' AND from_wallet_id IS NOT NULL "
            "AND to_wallet_id IS NOT NULL AND from_wallet_id <> to_wallet_id)",
            name="ck_operations_wallets_match_type",
        ),
        sa.ForeignKeyConstraint(["from_wallet_id"], ["wallets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["to_wallet_id"], ["wallets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_operations_from_wallet_created", "operations", ["from_wallet_id", "created_at"]
    )
    op.create_index("ix_operations_to_wallet_created", "operations", ["to_wallet_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_operations_to_wallet_created", table_name="operations")
    op.drop_index("ix_operations_from_wallet_created", table_name="operations")
    op.drop_table("operations")
    op.drop_table("idempotency_records")
    op.drop_table("wallets")
