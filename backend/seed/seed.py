"""Reset and seed demo data: employees, products with Hindi/Marathi aliases,
stock, and open sales orders (incl. order 4521 from the demo script).

Run:  python -m seed.seed
"""

import asyncio
from decimal import Decimal

from sqlalchemy import text

from app.db import SessionLocal, engine
from app.models import Employee, Inventory, Product, SalesOrder, SalesOrderLine

EMPLOYEES = [
    ("Ramesh Yadav", "employee", "hinglish"),
    ("Sunita Patil", "employee", "marathi"),
    ("Anil Mehta", "manager", "english"),
]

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

TABLES = [
    "audit_events", "approval_tasks", "pending_actions", "ledger_entries", "deliveries",
    "shipment_items", "shipments", "sales_order_lines", "sales_orders", "inventory",
    "products", "employees", "document_chunks",
]


async def seed() -> None:
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))

    async with SessionLocal() as db, db.begin():
        db.add_all(Employee(name=n, role=r, preferred_language=lang,
                            permissions=["approve", "undo"] if r == "manager" else [])
                   for n, r, lang in EMPLOYEES)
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

    print(f"Seeded {len(EMPLOYEES)} employees, {len(PRODUCTS)} products, {len(ORDERS)} orders.")


if __name__ == "__main__":
    asyncio.run(seed())
