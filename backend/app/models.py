"""Core entities from the architecture doc (section 7), plus SalesOrder and
PendingAction, which the read-back/confirm flow needs."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))  # employee | manager
    preferred_language: Mapped[str] = mapped_column(String(20), default="hinglish")
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    # Sign-in. Simple mode: login_id + PIN (stored hashed). Firebase mode: matched by email.
    login_id: Mapped[str | None] = mapped_column(String(60), unique=True)
    pin_hash: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200), unique=True)
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True)
    active: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Self sign-up with Firebase: "pending" until a manager approves (then None), or "rejected".
    signup_status: Mapped[str | None] = mapped_column(String(20))
    signed_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    # Names people actually say on the floor: Hindi/Marathi words, nicknames.
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    unit: Mapped[str] = mapped_column(String(20), default="carton")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)  # selling price
    # Weighted average purchase cost; updated on every receipt, used for cost of goods sold.
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (UniqueConstraint("product_id", "location"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    location: Mapped[str] = mapped_column(String(40), default="MAIN")
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    product: Mapped[Product] = relationship(lazy="joined")


class SalesOrder(Base):
    __tablename__ = "sales_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_ref: Mapped[str] = mapped_column(String(40), unique=True)
    customer: Mapped[str] = mapped_column(String(200))
    destination: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="open")
    lines: Mapped[list["SalesOrderLine"]] = relationship(lazy="selectin", back_populates="order")


class SalesOrderLine(Base):
    __tablename__ = "sales_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    order: Mapped[SalesOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship(lazy="joined")


class Shipment(Base):
    __tablename__ = "shipments"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_ref: Mapped[str | None] = mapped_column(String(40), index=True)
    destination: Mapped[str] = mapped_column(String(120))
    # created (stock reserved) -> dispatched -> delivered | failed ; cancelled
    status: Mapped[str] = mapped_column(String(20), default="created")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    items: Mapped[list["ShipmentItem"]] = relationship(lazy="selectin", back_populates="shipment")


class ShipmentItem(Base):
    __tablename__ = "shipment_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(40), default="MAIN")
    # Frozen when the shipment is committed: what we charged and what it cost us.
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    shipment: Mapped[Shipment] = relationship(back_populates="items")
    product: Mapped[Product] = relationship(lazy="joined")


class Delivery(Base):
    __tablename__ = "deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"))
    outcome: Mapped[str] = mapped_column(String(20))  # delivered | failed | partial
    remarks: Mapped[str | None] = mapped_column(Text)
    proof_ref: Mapped[str | None] = mapped_column(String(300))
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    # sale | payment | expense | purchase | supplier_payment. A reversal keeps the original
    # type with the opposite direction and points at what it reverses.
    type: Mapped[str] = mapped_column(String(20))
    party: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    direction: Mapped[str] = mapped_column(String(6))  # debit | credit
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipments.id"))
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_entries.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class PendingAction(Base):
    """A drafted write waiting for spoken confirmation (or manager approval)."""

    __tablename__ = "pending_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[str] = mapped_column(Text)
    risk: Mapped[str] = mapped_column(String(10))
    # draft -> committed | cancelled | superseded ; awaiting_approval (Day 2)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    # Conversation turn in which it was drafted; confirmation must come later.
    created_turn: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = _now()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApprovalTask(Base):
    __tablename__ = "approval_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    pending_action_id: Mapped[int] = mapped_column(ForeignKey("pending_actions.id"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Append-only: every tool call, approval and rollback."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str | None] = mapped_column(String(64), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    tool: Mapped[str] = mapped_column(String(60))
    input: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))  # ok | blocked | error
    reversal_ref: Mapped[int | None] = mapped_column(ForeignKey("audit_events.id"))
    created_at: Mapped[datetime] = _now()


class Document(Base):
    """A policy / SOP document the agent can answer from."""

    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str | None] = mapped_column(String(300))
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class DocumentChunk(Base):
    """A passage of an SOP with its embedding. Embeddings are plain float arrays ranked in
    Python: instant at SOP scale; move to pgvector if the library grows to many thousands."""

    __tablename__ = "document_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(120), index=True)  # Document.slug
    source: Mapped[str] = mapped_column(String(300))               # document title
    section: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(Float))


class Attachment(Base):
    """An uploaded file, e.g. a photo of a supplier's bill."""

    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="bill")
    path: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    extracted: Mapped[dict | None] = mapped_column(JSON)  # what Gemini read off the bill
    created_at: Mapped[datetime] = _now()


class Purchase(Base):
    """Stock received from a supplier, at a known rate."""

    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    supplier: Mapped[str | None] = mapped_column(String(200), index=True)
    bill_ref: Mapped[str | None] = mapped_column(String(80))
    attachment_id: Mapped[int | None] = mapped_column(ForeignKey("attachments.id"))
    location: Mapped[str] = mapped_column(String(40), default="MAIN")
    received_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    product: Mapped[Product] = relationship(lazy="joined")
