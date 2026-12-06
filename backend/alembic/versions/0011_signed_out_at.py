"""employees.signed_out_at: the admin can sign people out

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("signed_out_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("employees", "signed_out_at")
