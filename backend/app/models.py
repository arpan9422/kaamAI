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
from app.tenancy import SCOPED_TABLES, StoreScoped


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Store(Base):
    """One business (warehouse or shop). Everything else belongs to a store."""

    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Short code people type or scan to join, and floor phones use for PIN sign-in.
    code: Mapped[str] = mapped_column(String(12), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    city: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(30))
    gstin: Mapped[str | None] = mapped_column(String(20))
    # Store-wide overrides of rules.yaml: approval_limits, restricted_skus, duplicate_window_minutes...
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id", use_alter=True))
    created_at: Mapped[datetime] = _now()


class Translation(Base):
    """Screen text translated by Google Cloud Translation, kept so each phrase is paid for once.
    Shared by all stores: it holds app wording, not store data."""

    __tablename__ = "translations"
    __table_args__ = (UniqueConstraint("lang", "source_hash"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lang: Mapped[str] = mapped_column(String(8))
    source_hash: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Employee(Base):
    """A person. What they may do, and where, lives in their memberships."""

    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    preferred_language: Mapped[str] = mapped_column(String(20), default="hinglish")
    email: Mapped[str | None] = mapped_column(String(200), unique=True)
    phone: Mapped[str | None] = mapped_column(String(30))
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True)
    # Set by the KaamAI admin: every sign-in made before this stops working.
    signed_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class Position(Base):
    """A job in one store (Owner, Manager, Supervisor...) with what it may do."""

    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("store_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    limits: Mapped[dict] = mapped_column(JSON, default=dict)  # rupees; see app/permissions.LIMITS
    is_owner: Mapped[bool] = mapped_column(default=False, server_default="false")
    built_in: Mapped[bool] = mapped_column(default=False, server_default="false")


class Membership(Base):
    """A person in a store: their position and whether they are in."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("employee_id", "store_id"), UniqueConstraint("store_id", "login_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")  # pending | active | revoked | rejected
    # Floor-phone sign-in for this store: store code + login ID + PIN.
    login_id: Mapped[str | None] = mapped_column(String(60))
    pin_hash: Mapped[str | None] = mapped_column(String(200))
    invited_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    requested_at: Mapped[datetime] = _now()
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    employee: Mapped["Employee"] = relationship(lazy="joined", foreign_keys=[employee_id])
    position: Mapped["Position"] = relationship(lazy="joined")
    store: Mapped["Store"] = relationship(lazy="joined")


class Invite(Base):
    """A link the owner shares (WhatsApp/SMS): whoever opens it joins already approved."""

    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    contact: Mapped[str | None] = mapped_column(String(200))  # phone or email, for the owner's reference
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))


class Product(StoreScoped, Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("store_id", "sku"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    # Names people actually say on the floor: Hindi/Marathi words, nicknames.
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    unit: Mapped[str] = mapped_column(String(20), default="carton")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)  # selling price
    # Weighted average purchase cost; updated on every receipt, used for cost of goods sold.
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")


class Inventory(StoreScoped, Base):
    __tablename__ = "inventory"
    __table_args__ = (UniqueConstraint("store_id", "product_id", "location"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    location: Mapped[str] = mapped_column(String(40), default="MAIN")
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    product: Mapped[Product] = relationship(lazy="joined")


class SalesOrder(StoreScoped, Base):
    __tablename__ = "sales_orders"
    __table_args__ = (UniqueConstraint("store_id", "order_ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_ref: Mapped[str] = mapped_column(String(40))
    customer: Mapped[str] = mapped_column(String(200))
    destination: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="open")
    lines: Mapped[list["SalesOrderLine"]] = relationship(lazy="selectin", back_populates="order")


class SalesOrderLine(StoreScoped, Base):
    __tablename__ = "sales_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    order: Mapped[SalesOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship(lazy="joined")


class Shipment(StoreScoped, Base):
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


class ShipmentItem(StoreScoped, Base):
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


class Delivery(StoreScoped, Base):
    __tablename__ = "deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"))
    outcome: Mapped[str] = mapped_column(String(20))  # delivered | failed | partial
    remarks: Mapped[str | None] = mapped_column(Text)
    proof_ref: Mapped[str | None] = mapped_column(String(300))
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class LedgerEntry(StoreScoped, Base):
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    # sale | payment | expense | purchase | supplier_payment | opening_due | opening_payable
    # (balances brought in from a paper khata). A reversal keeps the original
    # type with the opposite direction and points at what it reverses.
    type: Mapped[str] = mapped_column(String(20))
    party: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    direction: Mapped[str] = mapped_column(String(6))  # debit | credit
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipments.id"))
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_entries.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class PendingAction(StoreScoped, Base):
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


class ApprovalTask(StoreScoped, Base):
    __tablename__ = "approval_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    pending_action_id: Mapped[int] = mapped_column(ForeignKey("pending_actions.id"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(StoreScoped, Base):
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


class Document(StoreScoped, Base):
    """A policy / SOP document the agent can answer from."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("store_id", "slug"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str | None] = mapped_column(String(300))
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()


class DocumentChunk(StoreScoped, Base):
    """A passage of an SOP with its embedding. Embeddings are plain float arrays ranked in
    Python: instant at SOP scale; move to pgvector if the library grows to many thousands."""

    __tablename__ = "document_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(120), index=True)  # Document.slug
    source: Mapped[str] = mapped_column(String(300))               # document title
    section: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(Float))


class Attachment(StoreScoped, Base):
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


class Purchase(StoreScoped, Base):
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


SCOPED_TABLES.update(m.__tablename__ for m in StoreScoped.__subclasses__())


class PurchaseOrder(StoreScoped, Base):
    """A purchase order drafted by smart reorder and approved by a person. Sending it to the
    supplier is done by that person (copy / share); nothing is ordered automatically."""

    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier: Mapped[str] = mapped_column(String(200))
    # draft -> sent -> received ; cancelled
    status: Mapped[str] = mapped_column(String(20), default="draft")
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now()
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(lazy="selectin", back_populates="order",
                                                            cascade="all, delete-orphan")


class PurchaseOrderLine(StoreScoped, Base):
    __tablename__ = "purchase_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    reason: Mapped[str | None] = mapped_column(Text)
    order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship(lazy="joined")


class CreditAccount(Base):
    """A store's AI credits. Not StoreScoped: only app/credits.py touches it, always with an
    explicit store_id (spends lock this row, and the admin top-up works across stores)."""

    __tablename__ = "credit_accounts"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True)
    trial_credits: Mapped[int] = mapped_column(Integer, default=0)
    trial_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Top-ups never expire. Overdraft (down to the grace floor) is kept here.
    paid_credits: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class CreditEntry(Base):
    """Every change to a store's credits: trial, top-up, AI use, trial expiry, adjustment."""

    __tablename__ = "credit_ledger"
    __table_args__ = (UniqueConstraint("store_id", "kind", "ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # trial | topup | usage | expire | adjust
    action: Mapped[str | None] = mapped_column(String(40))  # voice_turn, camera_count... for usage
    # Makes grants idempotent (a payment id later). Usage rows leave it empty.
    ref: Mapped[str | None] = mapped_column(String(120))
    balance_after: Mapped[int] = mapped_column(Integer)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _now()


class PageView(Base):
    """One page opened on the website, for the admin's traffic panel. No IP address and no
    cookie is kept: `visitor` is a hash that changes every day, so it only counts people per day."""

    __tablename__ = "page_views"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(80))  # grouped: /join/:code, /manager/money ...
    visitor: Mapped[str] = mapped_column(String(16))
    referrer: Mapped[str | None] = mapped_column(String(100))  # the other site's host only
    device: Mapped[str] = mapped_column(String(10))  # phone | desktop
    signed_in: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _now()


class SignIn(Base):
    """Each time someone signs in: when, how and on what device (for the admin page).
    No IP address is kept; the device is read from the browser's user-agent."""

    __tablename__ = "sign_ins"
    __table_args__ = (UniqueConstraint("employee_id", "method", "signed_in_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"))  # PIN sign-ins
    method: Mapped[str] = mapped_column(String(10))  # pin | firebase
    signed_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    device: Mapped[str] = mapped_column(String(80))  # "Android phone · Chrome"
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _now()
