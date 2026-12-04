"""many stores: stores, positions, memberships, invites; store_id on all business data

Existing data moves into store 1 ("KaamAI Demo Warehouse", Pune, code PUNE01). The first
manager becomes its Owner, other managers Managers, everyone else Floor workers; their
login IDs and PINs move to their membership.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-05 14:00:00
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

SCOPED = ["products", "inventory", "sales_orders", "sales_order_lines", "shipments", "shipment_items",
          "deliveries", "ledger_entries", "pending_actions", "approval_tasks", "audit_events", "documents",
          "document_chunks", "attachments", "purchases"]

OWNER = ["dispatch", "deliver", "receive_stock", "create_order", "record_payment", "record_expense", "pay_supplier",
         "see_money", "see_costs", "approve", "undo", "manage_team", "manage_positions", "manage_store"]
MANAGER = ["dispatch", "deliver", "receive_stock", "create_order", "record_payment", "record_expense", "pay_supplier",
           "see_money", "see_costs", "approve", "undo", "manage_team"]
FLOOR = ["dispatch", "deliver", "receive_stock", "create_order", "record_payment", "record_expense"]


def upgrade() -> None:
    op.create_table(
        "stores",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(12), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("city", sa.String(80)),
        sa.Column("address", sa.Text),
        sa.Column("phone", sa.String(30)),
        sa.Column("gstin", sa.String(20)),
        sa.Column("settings", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "positions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False, index=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("permissions", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("limits", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("is_owner", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("built_in", sa.Boolean, nullable=False, server_default="false"),
        sa.UniqueConstraint("store_id", "name"),
    )
    op.create_table(
        "memberships",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id"), nullable=False, index=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False, index=True),
        sa.Column("position_id", sa.Integer, sa.ForeignKey("positions.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("login_id", sa.String(60)),
        sa.Column("pin_hash", sa.String(200)),
        sa.Column("invited_by", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_by", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("employee_id", "store_id"),
        sa.UniqueConstraint("store_id", "login_id"),
    )
    op.create_table(
        "invites",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("contact", sa.String(200)),
        sa.Column("position_id", sa.Integer, sa.ForeignKey("positions.id"), nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("used_by", sa.Integer, sa.ForeignKey("employees.id")),
    )

    # Store 1 holds everything that exists today.
    conn = op.get_bind()
    conn.execute(sa.text("INSERT INTO stores (id, code, name, city, settings) "
                         "VALUES (1, 'PUNE01', 'KaamAI Demo Warehouse', 'Pune', '{}')"))
    conn.execute(sa.text("SELECT setval('stores_id_seq', 1)"))
    ids = {}
    for name, perms, owner in (("Owner", OWNER, True), ("Manager", MANAGER, False), ("Floor worker", FLOOR, False)):
        ids[name] = conn.execute(sa.text(
            "INSERT INTO positions (store_id, name, permissions, limits, is_owner, built_in) "
            "VALUES (1, :n, :p, '{}', :o, true) RETURNING id"), {"n": name, "p": perms, "o": owner}).scalar()

    owner_given = False
    rows = conn.execute(sa.text(
        "SELECT id, role, login_id, pin_hash, active, signup_status, signed_up_at FROM employees ORDER BY id")).all()
    for e in rows:
        if e.role == "manager" and not owner_given and e.active and not e.signup_status:
            position, owner_given = ids["Owner"], True
        else:
            position = ids["Manager"] if e.role == "manager" else ids["Floor worker"]
        status = e.signup_status or ("active" if e.active else "revoked")
        conn.execute(sa.text(
            "INSERT INTO memberships (employee_id, store_id, position_id, status, login_id, pin_hash, requested_at, "
            "joined_at) VALUES (:e, 1, :p, :s, :l, :h, COALESCE(:at, now()), CASE WHEN :joined THEN now() END)"),
            {"e": e.id, "p": position, "s": status, "l": e.login_id, "h": e.pin_hash, "at": e.signed_up_at,
             "joined": status == "active"})

    for t in SCOPED:
        op.add_column(t, sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=True))
        conn.execute(sa.text(f"UPDATE {t} SET store_id = 1"))
        op.alter_column(t, "store_id", nullable=False)
        op.create_index(f"ix_{t}_store_id", t, ["store_id"])

    # Unique keys are now per store.
    op.drop_constraint("products_sku_key", "products", type_="unique")
    op.create_unique_constraint("uq_products_store_sku", "products", ["store_id", "sku"])
    op.drop_constraint("sales_orders_order_ref_key", "sales_orders", type_="unique")
    op.create_unique_constraint("uq_sales_orders_store_ref", "sales_orders", ["store_id", "order_ref"])
    op.drop_constraint("documents_slug_key", "documents", type_="unique")
    op.create_unique_constraint("uq_documents_store_slug", "documents", ["store_id", "slug"])
    op.drop_constraint("inventory_product_id_location_key", "inventory", type_="unique")
    op.create_unique_constraint("uq_inventory_store_product_location", "inventory",
                                ["store_id", "product_id", "location"])

    # The person keeps who they are; what they may do moved to memberships.
    op.add_column("employees", sa.Column("phone", sa.String(30)))
    op.add_column("employees", sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                                         nullable=False))
    for col in ("role", "permissions", "login_id", "pin_hash", "active", "signup_status", "signed_up_at"):
        op.drop_column("employees", col)


def downgrade() -> None:
    raise NotImplementedError("Going back to a single store would merge every store's data; restore a backup.")
