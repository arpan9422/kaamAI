"""Reset and seed demo data: two stores, their people and positions, products with
Hindi/Marathi aliases, stock, and open sales orders (incl. order 4521 from the demo script).

Store 1 "KaamAI Demo Warehouse" (Pune, code PUNE01) has the full demo. Store 2 "Nashik
Fresh Mart" (code NASHK2) has its own smaller catalogue and an order also numbered 4521,
to show that stores never see each other's data.

Run:  python -m seed.seed
"""

import asyncio
from functools import lru_cache
from pathlib import Path
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from app.auth import hash_pin
from app.db import SessionLocal, engine
from app.models import (AuditEvent, Employee, Inventory, LedgerEntry, Membership, PendingAction, Position, Product,
                        Purchase, SalesOrder, SalesOrderLine, Shipment, ShipmentItem, Store)
from app.permissions import BUILT_IN, TEMPLATES
from app.tenancy import store_scope, unscoped

# Demo sign-ins for store 1 (floor phones: store code + login ID + PIN; Firebase matches by email).
# role: "manager" = the first is the Owner, the rest Managers; "employee" = Floor worker.
# DEMO ONLY: change or remove before any real use.
EMPLOYEES = [
    # name, role, language, login ID, PIN, email
    ("Ramesh Yadav", "employee", "hinglish", "ramesh", "1111", "ramesh@example.com"),
    ("Sunita Patil", "employee", "marathi", "sunita", "2222", "sunita@example.com"),
    ("Anil Mehta", "manager", "english", "anil", "9999", "anil@example.com"),
    ("Kavita Joshi", "manager", "marathi", "kavita", "5555", "kavita@example.com"),
]

DEMO_CREDITS = 5000

STORES = [
    # id, code, name, city
    (1, "PUNE01", "KaamAI Demo Warehouse", "Pune"),
    (2, "NASHK2", "Nashik Fresh Mart", "Nashik"),
]
# Store 2's own people (store code NASHK2).
STORE2_PEOPLE = [
    ("Meera Kulkarni", "manager", "marathi", "meera", "7777", "meera@example.com"),
    ("Raju Pawar", "employee", "hinglish", "raju", "3333", "raju@example.com"),
]
# Store 2's smaller catalogue: (sku, on hand). Same SKUs and even the same order number as
# store 1, so a leak between stores would show at once.
STORE2_STOCK = [("BISC-GLU", 30), ("RICE-BAS-25", 12), ("SUGAR-50", 25), ("OIL-SUN-15", 18), ("ATTA-10", 40)]
STORE2_ORDERS = [("4521", "Nashik Kirana Bhandar", "Nashik", [("BISC-GLU", 20), ("SUGAR-50", 5)])]


@lru_cache
def _pin_hash(pin: str) -> str:
    return hash_pin(pin)  # cached: hashing is deliberately slow and tests reseed often

# sku, name, unit, unit price (INR), on-hand, aliases
PRODUCTS = [
    ("BISC-GLU", "Glucose Biscuits (carton of 48)", "carton", 480, 120,
     ["biscuit", "biscuits", "glucose biscuit", "बिस्कुट", "parle wala", "biskit"]),
    ("RICE-BAS-25", "Basmati Rice 25 kg bag", "bag", 2100, 80,
     ["chawal", "rice", "basmati", "चावल", "tandul", "तांदूळ", "rice bag"]),
    ("RICE-SON-25", "Sona Masoori Rice 25 kg bag", "bag", 1450, 60,
     ["sona masoori", "sona chawal", "masoori"]),
    ("ATTA-10", "Wheat Flour (Atta) 10 kg bag", "bag", 420, 150,
     ["atta", "aata", "आटा", "gehu ka atta", "kanik", "कणीक", "wheat flour"]),
    ("SUGAR-50", "Sugar 50 kg bag", "bag", 2050, 40,
     ["cheeni", "chini", "sugar", "चीनी", "sakhar", "साखर", "shakkar"]),
    ("DAL-TOOR-25", "Toor Dal 25 kg bag", "bag", 3300, 35,
     ["toor dal", "tur dal", "arhar", "अरहर", "तूर डाळ", "toor"]),
    ("DAL-MOONG-25", "Moong Dal 25 kg bag", "bag", 3100, 25,
     ["moong dal", "mung", "मूंग", "moong"]),
    ("DAL-CHANA-25", "Chana Dal 25 kg bag", "bag", 2400, 30,
     ["chana dal", "chana", "चना", "harbhara dal"]),
    ("BESAN-10", "Besan 10 kg bag", "bag", 900, 40, ["besan", "बेसन", "gram flour"]),
    ("OIL-SUN-15", "Sunflower Oil 15 L tin", "tin", 1950, 70,
     ["tel", "oil", "तेल", "sunflower", "refined oil", "oil tin"]),
    ("OIL-MUS-15", "Mustard Oil 15 L tin", "tin", 2200, 30,
     ["sarson tel", "mustard oil", "सरसों का तेल", "sarso"]),
    ("GHEE-15", "Cow Ghee 15 kg tin", "tin", 8900, 5, ["ghee", "घी", "toop", "तूप"]),
    ("SALT-1", "Iodised Salt 1 kg (carton of 25)", "carton", 300, 200,
     ["namak", "salt", "नमक", "meeth", "मीठ"]),
    ("TEA-250", "Tea Leaves 250 g (carton of 40)", "carton", 4200, 45,
     ["chai patti", "tea", "चाय पत्ती", "chaha", "चहा"]),
    ("POHA-25", "Poha 25 kg bag", "bag", 1300, 30, ["poha", "pohe", "पोहा", "पोहे", "chivda"]),
    ("JAGGERY-30", "Jaggery 30 kg box", "box", 1500, 20, ["gud", "gur", "गुड़", "gul", "गूळ", "jaggery"]),
    ("DETER-1", "Detergent Powder 1 kg (carton of 20)", "carton", 1600, 90,
     ["surf", "detergent", "washing powder", "sabun powder", "kapde ka powder"]),
    ("SOAP-BATH", "Bath Soap (carton of 72)", "carton", 2300, 50, ["sabun", "soap", "साबुन", "nahane ka sabun"]),
    ("MATCH-10", "Matchbox (carton of 1000)", "carton", 900, 60, ["machis", "maachis", "माचिस", "kaadi peti"]),
    ("AGAR-12", "Agarbatti (carton of 144)", "carton", 1700, 25, ["agarbatti", "अगरबत्ती", "dhoop"]),
    ("MILKPWD-1", "Milk Powder 1 kg (carton of 12)", "carton", 4800, 15, ["milk powder", "doodh powder", "दूध पाउडर"]),
    ("NOODLE-12", "Instant Noodles (carton of 96)", "carton", 1150, 75, ["noodles", "maggi wala", "नूडल्स"]),
    ("WATER-1L", "Packaged Water 1 L (carton of 12)", "carton", 120, 300, ["paani", "water", "पानी", "bottle", "bisleri wala"]),
    ("SPICE-HALDI", "Turmeric Powder 500 g (carton of 20)", "carton", 1900, 40, ["haldi", "हल्दी", "halad", "turmeric"]),
]

# order_ref, customer, destination, [(sku, qty)]
ORDERS = [
    ("4521", "Sharma Traders", "Pune", [("BISC-GLU", 60)]),
    ("4522", "Patil Kirana Stores", "Nashik", [("RICE-BAS-25", 20), ("OIL-SUN-15", 10)]),
    ("4523", "Gupta Wholesale", "Mumbai", [("ATTA-10", 50)]),
    ("4524", "Deshmukh Supermart", "Nagpur", [("SUGAR-50", 15)]),
    ("4525", "Joshi General Store", "Pune", [("GHEE-15", 8)]),
    ("4530", "Khan Brothers", "Aurangabad", [("DETER-1", 25), ("SOAP-BATH", 10)]),
]

# Opening balances (earlier unpaid invoices): customer, amount owed
OPENING_BALANCES = [("Sharma Traders", 35000), ("Patil Kirana Stores", 12000), ("Gupta Wholesale", 64000)]

# Who we buy each product family from.
SUPPLIERS = {
    "Shree Traders": ["RICE-BAS-25", "RICE-SON-25", "DAL-TOOR-25", "DAL-MOONG-25", "DAL-CHANA-25"],
    "Maharashtra Oil Mills": ["OIL-SUN-15", "OIL-MUS-15"],
    "Amul Depot": ["GHEE-15", "MILKPWD-1"],
    "Satara Agro": ["ATTA-10", "BESAN-10", "SUGAR-50", "POHA-25", "JAGGERY-30", "SPICE-HALDI"],
}
DEFAULT_SUPPLIER = "Pune FMCG Distributors"
# Unpaid amount left with each supplier after the history below.
SUPPLIER_DUES = {"Shree Traders": 48000, "Maharashtra Oil Mills": 22000, "Amul Depot": 31000,
                 "Satara Agro": 15000, DEFAULT_SUPPLIER: 9000}

# Earlier sales (already fulfilled and paid) so profit & loss has a history.
HISTORY_CUSTOMERS = [("Kulkarni Stores", "Pune"), ("Shinde Mart", "Satara"), ("Deshpande & Sons", "Kolhapur")]

SOP_DIR = Path(__file__).with_name("sops")

TABLES = [
    "credit_ledger", "credit_accounts",
    "purchase_order_lines", "purchase_orders",
    "invites", "memberships", "positions", "stores",
    "documents", "purchases", "attachments", "audit_events", "approval_tasks", "pending_actions", "ledger_entries", "deliveries",
    "shipment_items", "shipments", "sales_order_lines", "sales_orders", "inventory",
    "products", "employees", "document_chunks",
]


def supplier_for(sku: str) -> str:
    return next((sup for sup, skus in SUPPLIERS.items() if sku in skus), DEFAULT_SUPPLIER)


async def seed(history: bool = True, sops: bool = True) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))

    with unscoped():
        async with SessionLocal() as db, db.begin():
            await _stores_and_people(db)
    from app import credits

    for store_id, *_ in STORES:  # a demo never stalls on credits
        await credits.start_trial(store_id)
        await credits.grant(store_id, "topup", DEMO_CREDITS, ref="seed", note="Demo credits")
    with store_scope(1):
        await _store1(history)
    with store_scope(2):
        await _store2()
    print(f"Seeded {len(STORES)} stores, {len(EMPLOYEES) + len(STORE2_PEOPLE)} people, "
          f"{len(PRODUCTS)} products, {len(ORDERS)} orders in store 1.")
    if sops:
        with store_scope(1):
            await seed_sops()
        from app.api.team import _copy_default_sops

        await _copy_default_sops(2)


async def _stores_and_people(db) -> None:
    now = datetime.now(UTC)
    db.add_all(Store(id=i, code=code, name=name, city=city, settings={}) for i, code, name, city in STORES)
    await db.flush()
    await db.execute(text("SELECT setval('stores_id_seq', (SELECT max(id) FROM stores))"))
    for store_id, people in ((1, EMPLOYEES), (2, STORE2_PEOPLE)):
        positions = {n: Position(store_id=store_id, name=n, permissions=list(p["permissions"]),
                                 limits=dict(p["limits"]), is_owner=p.get("is_owner", False), built_in=True)
                     for n, p in BUILT_IN.items()}
        sup = TEMPLATES["Supervisor"]
        positions["Supervisor"] = Position(store_id=store_id, name="Supervisor", permissions=list(sup["permissions"]),
                                           limits=dict(sup["limits"]))
        db.add_all(positions.values())
        await db.flush()
        owner_given = False
        for n, r, lang, login, pin, email in people:
            e = await db.scalar(text("SELECT id FROM employees WHERE email = :e"), {"e": email})
            if e is None:
                person = Employee(name=n, preferred_language=lang, email=email)
                db.add(person)
                await db.flush()
                e = person.id
            if r == "manager" and not owner_given:
                pos, owner_given = positions["Owner"], True
            else:
                pos = positions["Manager" if r == "manager" else "Floor worker"]
            db.add(Membership(employee_id=e, store_id=store_id, position_id=pos.id, status="active",
                              login_id=login, pin_hash=_pin_hash(pin), joined_at=now))


async def _store1(history: bool) -> None:
    async with SessionLocal() as db, db.begin():
        by_sku: dict[str, Product] = {}
        for sku, name, unit, price, stock, aliases in PRODUCTS:
            p = Product(sku=sku, name=name, unit=unit, unit_price=Decimal(price), aliases=aliases)
            db.add(p)
            by_sku[sku] = p
            db.add(Inventory(product=p, location="MAIN", on_hand=stock, reserved=0))
        await db.flush()
        for ref, customer, dest, lines in ORDERS:
            order = SalesOrder(order_ref=ref, customer=customer, destination=dest)
            order.lines = [SalesOrderLine(product_id=by_sku[s].id, quantity=q) for s, q in lines]
            db.add(order)
        db.add_all(LedgerEntry(type="sale", party=c, amount=Decimal(a), direction="debit")
                   for c, a in OPENING_BALANCES)

        # Purchase history: two earlier buys per product; rates crept up ~2-3%.
        now = datetime.now(UTC)
        bought: dict[str, Decimal] = {}
        for sku, p in by_sku.items():
            sup = supplier_for(sku)
            c1 = (p.unit_price * Decimal("0.80")).quantize(Decimal("1"))
            c2 = (p.unit_price * Decimal("0.82")).quantize(Decimal("1"))
            p.avg_cost = ((c1 + c2) / 2).quantize(Decimal("0.01"))
            for days, cost, qty in ((40, c1, 60), (14, c2, 40)):
                at = now - timedelta(days=days)
                db.add(Purchase(product=p, quantity=qty, unit_cost=cost, total_cost=cost * qty, supplier=sup,
                                bill_ref=f"{sup[:3].upper()}-{1000 + p.id * 7 + days}", created_at=at))
                bought[sup] = bought.get(sup, Decimal(0)) + cost * qty
        for sup, total in bought.items():
            db.add(LedgerEntry(type="purchase", party=sup, amount=total, direction="credit",
                               created_at=now - timedelta(days=14)))
            paid = total - Decimal(SUPPLIER_DUES.get(sup, 0))
            db.add(LedgerEntry(type="supplier_payment", party=sup, amount=paid, direction="debit",
                               created_at=now - timedelta(days=7)))

        if history:
            await _sales_history(db, by_sku, now)


async def _store2() -> None:
    names = {sku: (name, unit, price, aliases) for sku, name, unit, price, _stock, aliases in PRODUCTS}
    async with SessionLocal() as db, db.begin():
        by_sku: dict[str, Product] = {}
        for sku, stock in STORE2_STOCK:
            name, unit, price, aliases = names[sku]
            p = Product(sku=sku, name=name, unit=unit, unit_price=Decimal(price), aliases=aliases,
                        avg_cost=(Decimal(price) * Decimal("0.83")).quantize(Decimal("0.01")))
            db.add(p)
            by_sku[sku] = p
            db.add(Inventory(product=p, location="MAIN", on_hand=stock, reserved=0))
        await db.flush()
        for ref, customer, dest, lines in STORE2_ORDERS:
            order = SalesOrder(order_ref=ref, customer=customer, destination=dest)
            order.lines = [SalesOrderLine(product_id=by_sku[s].id, quantity=q) for s, q in lines]
            db.add(order)
        db.add(LedgerEntry(type="sale", party="Nashik Kirana Bhandar", amount=Decimal(8000), direction="debit"))


async def seed_sops() -> None:
    """Embed the sample SOPs (needs GEMINI_API_KEY)."""
    from app import knowledge
    from app.config import get_settings

    if not get_settings().gemini_api_key:
        print("Skipped SOPs: set GEMINI_API_KEY to embed them.")
        return
    async with SessionLocal() as db, db.begin():
        for f in sorted(SOP_DIR.glob("*.md")):
            await knowledge.ingest(db, text=f.read_text(encoding="utf-8"), filename=f.name)
    print(f"Embedded {len(list(SOP_DIR.glob('*.md')))} SOPs.")


async def _sales_history(db, by_sku: dict, now: datetime) -> None:
    """A month of past, fully paid sales and some expenses, for profit & loss."""
    import random

    rng = random.Random(7)
    skus = list(by_sku)
    for n in range(24):
        at = now - timedelta(days=rng.randint(1, 28), hours=rng.randint(0, 8))
        customer, dest = rng.choice(HISTORY_CUSTOMERS)
        ref = f"44{n:02d}"
        picks = rng.sample(skus, rng.randint(1, 3))
        order = SalesOrder(order_ref=ref, customer=customer, destination=dest, status="fulfilled")
        order.lines = [SalesOrderLine(product_id=by_sku[s].id, quantity=rng.randint(5, 25)) for s in picks]
        db.add(order)
        ship = Shipment(order_ref=ref, destination=dest, status="delivered", created_by=rng.choice([1, 2]),
                        created_at=at, dispatched_at=at)
        ship.items = [ShipmentItem(product_id=l.product_id, quantity=l.quantity,
                                   unit_price=by_sku[s].unit_price, unit_cost=by_sku[s].avg_cost)
                      for s, l in zip(picks, order.lines)]
        db.add(ship)
        await db.flush()
        value = sum(i.unit_price * i.quantity for i in ship.items)
        db.add(LedgerEntry(type="sale", party=customer, amount=value, direction="debit", shipment_id=ship.id,
                           created_at=at))
        via = {"via": "screen"} if rng.random() < 0.3 else {}
        db.add(AuditEvent(actor_id=ship.created_by, tool="create_shipment", input={"order_ref": ref, **via},
                          result={"status": "needs_confirmation"}, status="ok", created_at=at - timedelta(minutes=2)))
        db.add(AuditEvent(actor_id=ship.created_by, tool="confirm_action", input=via,
                          result={"status": "committed", "shipment_id": ship.id}, status="ok", created_at=at))
        db.add(PendingAction(session_id=f"history-{n}", employee_id=ship.created_by, kind="create_shipment",
                             payload={"order_ref": ref}, summary=f"Dispatch order {ref} to {dest}.", risk="medium",
                             status="committed", result={"shipment_id": ship.id}, created_at=at, resolved_at=at))
        db.add(LedgerEntry(type="payment", party=customer, amount=value, direction="credit",
                           created_at=at + timedelta(days=1)))
    # Lookups and the odd block on most days.
    for day in range(1, 14):
        at = now - timedelta(days=day, hours=rng.randint(1, 8))
        for _ in range(rng.randint(2, 6)):
            p = by_sku[rng.choice(skus)]
            customer, _ = rng.choice(HISTORY_CUSTOMERS)
            tool, args, result = rng.choice([
                ("check_stock", {"product": p.aliases[0] if p.aliases else p.name},
                 {"ok": True, "product": {"sku": p.sku, "name": p.name, "unit": p.unit},
                  "available_total": rng.randint(20, 150)}),
                ("get_order", {"order_ref": f"44{rng.randint(0, 23):02d}"},
                 {"ok": True, "order_ref": f"44{rng.randint(0, 23):02d}", "customer": customer}),
                ("get_shipment", {}, {"ok": True, "shipment_id": rng.randint(1, 24), "status": "delivered"}),
            ])
            db.add(AuditEvent(actor_id=rng.choice([1, 2]), tool=tool, input=args, result=result, status="ok",
                              created_at=at))
        if rng.random() < 0.6:
            reason, error = rng.choice([
                ("duplicate", "Looks like a duplicate: the same items already went out as a shipment a few minutes ago."),
                ("insufficient_stock", "Only 5 tin of Cow Ghee 15 kg tin available, 8 requested."),
                ("over_order", "Order has only 10 bag left to ship, not 15."),
                ("insufficient_stock", "Only 12 carton of Milk Powder available, 20 requested."),
            ])
            db.add(AuditEvent(actor_id=rng.choice([1, 2]), tool="create_shipment", input={},
                              result={"status": "blocked", "reason": reason, "error": error}, status="blocked",
                              created_at=at))
    for days, cat, amt, to in ((3, "fuel", 2400, "HP pump"), (6, "labour", 4500, "Loading team"),
                               (11, "transport", 3800, "Ganesh Transport"), (19, "maintenance", 1600, "Forklift"),
                               (25, "fuel", 2100, "HP pump")):
        db.add(LedgerEntry(type="expense", party=to, amount=Decimal(amt), direction="debit",
                           created_at=now - timedelta(days=days)))


if __name__ == "__main__":
    asyncio.run(seed())
