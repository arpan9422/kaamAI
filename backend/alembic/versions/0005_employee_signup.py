"""employee self sign-up (Firebase) waiting for a manager

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-05 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # None = a normal account; "pending" = signed up, waiting for a manager; "rejected".
    op.add_column('employees', sa.Column('signup_status', sa.String(length=20), nullable=True))
    op.add_column('employees', sa.Column('signed_up_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('employees', 'signed_up_at')
    op.drop_column('employees', 'signup_status')
