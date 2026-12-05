"""What a person may do in a store: their position's permissions and money limits.

A store owner builds positions (Manager, Supervisor, Accountant...) out of a fixed set of
permissions, each with a plain-language label for the screen, and rupee limits that
override the store's settings, which override rules.yaml.
"""

from dataclasses import dataclass, field
from decimal import Decimal

# key: (group, short label, one-line explanation shown in the position editor)
PERMISSIONS: dict[str, tuple[str, str, str]] = {
    "dispatch": ("Floor work", "Dispatch goods", "Create shipments against orders and mark them dispatched."),
    "deliver": ("Floor work", "Record deliveries", "Confirm a shipment was delivered, failed or partly delivered."),
    "receive_stock": ("Floor work", "Receive stock", "Add goods that arrived from a supplier, with the rate."),
    "create_order": ("Floor work", "Take new orders", "Draft a customer order (it still needs approval unless they can approve)."),
    "record_payment": ("Money", "Record payments received", "Note money customers paid us."),
    "record_expense": ("Money", "Record expenses", "Note money the store spent: fuel, labour, transport."),
    "pay_supplier": ("Money", "Pay suppliers", "Record payments the store made to suppliers."),
    "see_money": ("Money", "See balances", "Who owes us and whom we owe; the ledger."),
    "see_costs": ("Money", "See costs and profit", "Purchase costs, stock value, margins and profit."),
    "approve": ("Approvals", "Approve requests", "Say yes or no to actions above the limits, up to their own approval limit."),
    "undo": ("Approvals", "Undo saved actions", "Reverse a saved shipment, payment or receipt."),
    "manage_team": ("Running the store", "Manage the team", "Let people in, invite them, change positions, take access away."),
    "manage_positions": ("Running the store", "Edit positions", "Create positions and choose what each can do."),
    "manage_store": ("Running the store", "Store settings", "Store details, store-wide limits and the join code."),
}
ALL = frozenset(PERMISSIONS)
# Only an owner can hand these out, so nobody can promote themselves past the owner.
OWNER_ONLY = frozenset({"manage_positions", "manage_store"})

# Rupee limits a position can set. Above the first five, an action needs approval;
# approve_up_to is the largest action this position may approve.
LIMITS: dict[str, str] = {
    "dispatch_value": "Dispatch value without approval",
    "payment_amount": "Payment received without approval",
    "expense_amount": "Expense without approval",
    "receive_value": "Stock received (at cost) without approval",
    "supplier_payment": "Supplier payment without approval",
    "approve_up_to": "Can approve actions worth up to",
}

# Positions every new store starts with (built in), plus one-tap templates.
BUILT_IN = {
    "Owner": {"permissions": sorted(ALL), "limits": {}, "is_owner": True},
    "Manager": {"permissions": ["dispatch", "deliver", "receive_stock", "create_order", "record_payment",
                                "record_expense", "pay_supplier", "see_money", "see_costs", "approve", "undo",
                                "manage_team"], "limits": {}},
    "Floor worker": {"permissions": ["dispatch", "deliver", "receive_stock", "create_order", "record_payment",
                                     "record_expense"], "limits": {}},
}
TEMPLATES = {
    "Supervisor": {"permissions": ["dispatch", "deliver", "receive_stock", "create_order", "record_payment",
                                   "record_expense", "approve"], "limits": {"approve_up_to": 100000}},
    "Accountant": {"permissions": ["record_payment", "record_expense", "pay_supplier", "see_money", "see_costs"],
                   "limits": {}},
    "Driver": {"permissions": ["deliver"], "limits": {}},
}

# Which permission each action (draft kind) needs.
ACTION_PERMISSION = {
    "create_shipment": "dispatch",
    "update_dispatch_status": "dispatch",
    "record_delivery": "deliver",
    "receive_stock": "receive_stock",
    "create_order": "create_order",
    "record_payment": "record_payment",
    "record_expense": "record_expense",
    "pay_supplier": "pay_supplier",
    "undo_transaction": "undo",
}
# Voice tools that show money or change it: the caller needs ANY one of these. A party's
# balance and a supplier's last rate stay open to the people who collect and receive, who
# need them for their own work; the whole book and profit do not.
TOOL_PERMISSION: dict[str, tuple[str, ...]] = {
    "get_profit": ("see_costs",),
    "get_reorder_suggestions": ("see_costs",),
    "get_balance": ("see_money", "record_payment"),
    "get_money_owed": ("see_money",),
    "get_payable": ("see_money", "pay_supplier"),
    "get_last_price": ("see_costs", "receive_stock"),
    "pay_supplier": ("pay_supplier",),
    "undo_transaction": ("undo",),
}


@dataclass(frozen=True)
class Member:
    """A person acting in one store."""

    employee_id: int
    name: str
    store_id: int
    store_name: str
    membership_id: int
    position: str
    permissions: frozenset[str]
    is_owner: bool = False
    language: str = "hinglish"
    # Resolved limits (position > store > rules.yaml), rupees.
    limits: dict[str, Decimal] = field(default_factory=dict)

    @property
    def id(self) -> int:
        return self.employee_id

    @property
    def role(self) -> str:
        """For screens and the agent: "owner", "manager" (has a desk) or "employee"."""
        return "owner" if self.is_owner else "manager" if self.is_manager else "employee"

    def can(self, permission: str) -> bool:
        return self.is_owner or permission in self.permissions

    @property
    def is_manager(self) -> bool:
        """Has a desk: anyone who approves, runs the team or sees the money."""
        return self.is_owner or bool(self.permissions & {"approve", "manage_team", "see_money", "see_costs"})

    def limit(self, key: str) -> Decimal | None:
        return self.limits.get(key)


def resolve_limits(position_limits: dict | None, store_settings: dict | None, defaults: dict) -> dict[str, Decimal]:
    store_limits = (store_settings or {}).get("approval_limits") or {}
    out: dict[str, Decimal] = {}
    for key in LIMITS:
        for source in (position_limits or {}, store_limits, defaults):
            if source.get(key) not in (None, ""):
                out[key] = Decimal(str(source[key]))
                break
    return out


def describe(permissions: list[str] | frozenset[str]) -> list[str]:
    return [PERMISSIONS[p][1] for p in PERMISSIONS if p in permissions]
