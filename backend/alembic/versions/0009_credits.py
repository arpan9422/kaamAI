"""credits: AI credits per store (free trial, top-ups, usage ledger)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06 10:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

TRIAL, TRIAL_DAYS = 500, 14


def upgrade() -> None:
    op.create_table(
        "credit_accounts",
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("trial_credits", sa.Integer, nullable=False, server_default="0"),
        sa.Column("trial_expires_at", sa.DateTime(timezone=True)),
        sa.Column("paid_credits", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "credit_ledger",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("delta", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("action", sa.String(40)),
        sa.Column("ref", sa.String(120)),
        sa.Column("balance_after", sa.Integer, nullable=False),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("meta", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("store_id", "kind", "ref"),
    )
    op.create_index("ix_credit_ledger_store_created", "credit_ledger", ["store_id", "created_at"])
    # Every store that already exists starts a fresh free trial.
    op.execute(f"""
        INSERT INTO credit_accounts (store_id, trial_credits, trial_expires_at, paid_credits)
        SELECT id, {TRIAL}, now() + interval '{TRIAL_DAYS} days', 0 FROM stores
    """)
    op.execute(f"""
        INSERT INTO credit_ledger (store_id, delta, kind, ref, balance_after, meta)
        SELECT id, {TRIAL}, 'trial', 'trial', {TRIAL}, '{{}}' FROM stores
    """)


def downgrade() -> None:
    op.drop_index("ix_credit_ledger_store_created", table_name="credit_ledger")
    op.drop_table("credit_ledger")
    op.drop_table("credit_accounts")
