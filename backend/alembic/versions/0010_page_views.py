"""page_views: website visits for the admin page

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07 10:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "page_views",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("path", sa.String(80), nullable=False),
        sa.Column("visitor", sa.String(16), nullable=False),
        sa.Column("referrer", sa.String(100)),
        sa.Column("device", sa.String(10), nullable=False),
        sa.Column("signed_in", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_page_views_created", "page_views", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_page_views_created", table_name="page_views")
    op.drop_table("page_views")
