"""Paper register import: photograph the old stock register or khata book, Gemini reads
the handwriting (Hindi, Marathi or English), we match each row to our products or
parties, the person checks every row, and only then is anything saved.

Saving a stock register sets each product's stock at the main location (and its cost, if
we had none). Saving a khata adds opening balances: customers who owe us and suppliers we
owe. One transaction, one audit entry pointing back at the photos."""

import asyncio
import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app import bills, credits, events
from app.config import get_settings
from app.db import SessionLocal
from app.models import Attachment, AuditEvent, Inventory, LedgerEntry, Product
from app.permissions import Member
from app.resolve import _norm, resolve_from
from app.tools.orders import resolve_customer
from app.tools.purchases import resolve_supplier

Kind = Literal["stock", "khata"]
MAX_PHOTOS = 10

STOCK_PROMPT = """These are photos of pages from a small Indian shop's or warehouse's stock
register, usually handwritten, in Hindi, Marathi or English (often mixed, sometimes in
Devanagari, sometimes Hinglish in Latin letters). Read every item row and return:
- name: the item exactly as written (keep the original script)
- name_en: the everyday English or Hinglish name a shopkeeper would say (e.g. "Toor Dal", "Basmati Rice")
- aliases_hi / aliases_mr: one or two names for it in Hindi and in Marathi, in Devanagari
- quantity: the CURRENT stock in the row (the latest balance if the row has several columns)
- unit: bag, carton, tin, box, kg, packet, piece... as written
- rate: price per unit in rupees, if written
- photo: which photo (1, 2, 3...) the row is on
- unsure: true if any part of the row is hard to read (smudged, overwritten, cut off)
Numbers must be plain numbers. Skip totals, headings and crossed-out rows. Never invent a row."""

KHATA_PROMPT = """These are photos of pages from a small Indian business's khata (credit book),
usually handwritten, in Hindi, Marathi or English. For every person or business with a
balance, return:
- name: the name exactly as written (keep the original script)
- name_en: the name in Latin letters as it would be typed (e.g. "Sharma Traders")
- amount: the balance still due, in rupees (the latest running balance if several are written)
- side: "owes_us" if they owe the business money (lena, baaki, udhaar given, येणे),
  "we_owe" if the business owes them (dena, supplier dues, देणे)
- photo: which photo (1, 2, 3...) the row is on
- unsure: true if the name, amount or side is hard to read or unclear
Numbers must be plain numbers. Skip rows that are settled (zero, crossed out, "jama"). Never invent a row."""

ROW = {"photo": {"type": "integer"}, "unsure": {"type": "boolean"}, "name": {"type": "string"},
       "name_en": {"type": "string"}}
SCHEMAS = {
    "stock": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
        **ROW, "quantity": {"type": "number"}, "unit": {"type": "string"}, "rate": {"type": "number"},
        "aliases_hi": {"type": "array", "items": {"type": "string"}},
        "aliases_mr": {"type": "array", "items": {"type": "string"}}},
        "required": ["name", "quantity"]}}}, "required": ["rows"]},
    "khata": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
        **ROW, "amount": {"type": "number"}, "side": {"type": "string", "enum": ["owes_us", "we_owe"]}},
        "required": ["name", "amount", "side"]}}}, "required": ["rows"]},
}


class ImportError_(Exception):
    pass


async def read_register(images: list[tuple[bytes, str]], kind: Kind) -> dict:
    """Tests replace this with a fake."""
    return await bills.ask_images(images, STOCK_PROMPT if kind == "stock" else KHATA_PROMPT, SCHEMAS[kind],
                                  busy="Reading the register is busy right now. Try again in a minute.")


PARALLEL_PAGES = 4


async def read_pages(photos: list[tuple[bytes, str]], kind: Kind) -> tuple[dict, list[str]]:
    """Each page is read on its own, up to four at once: faster than one big request, and
    one unreadable page doesn't sink the rest. Rows keep their page number."""
    if len(photos) == 1:
        try:
            return await read_register(photos, kind), []
        except bills.BillError as e:
            raise ImportError_(str(e)) from e
    gate = asyncio.Semaphore(PARALLEL_PAGES)

    async def page(photo: tuple[bytes, str]) -> dict:
        async with gate:
            return await read_register([photo], kind)

    results = await asyncio.gather(*(page(ph) for ph in photos), return_exceptions=True)
    rows, problems = [], []
    for n, res in enumerate(results, 1):
        if isinstance(res, BaseException):
            problems.append(f"Page {n} could not be read. Take a clearer photo of it and add it again.")
            continue
        rows += [{**r, "photo": n} for r in res.get("rows") or []]
    if len(problems) == len(photos):
        first = results[0]
        raise ImportError_(str(first) if isinstance(first, bills.BillError)
                           else "Reading the register is busy right now. Try again in a minute.")
    return {"rows": rows}, problems


def _num(v) -> float | None:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


async def scan(photos: list[tuple[bytes, str]], kind: Kind, member: Member) -> dict:
    if not photos:
        raise ImportError_("Add at least one photo of the register.")
    if len(photos) > MAX_PHOTOS:
        raise ImportError_(f"At most {MAX_PHOTOS} photos at a time.")
    for _, mime in photos:
        if mime not in bills.ALLOWED or mime == "application/pdf":
            raise ImportError_("Add photos (JPG, PNG, WEBP or HEIC) of the register pages.")
    await credits.ensure(member.store_id)
    try:
        names = [bills.store_file(d, m) for d, m in photos]
    except bills.BillError as e:
        raise ImportError_(str(e)) from e
    async with SessionLocal() as db, db.begin():
        saved = [Attachment(kind="register", path=n, mime=m, size=len(d), uploaded_by=member.employee_id)
                 for n, (d, m) in zip(names, photos)]
        db.add_all(saved)
        await db.flush()
        ids = [a.id for a in saved]

    extracted, problems = await read_pages(photos, kind)
    await credits.spend(member.store_id, "register_page", n=len(photos) - len(problems), employee_id=member.employee_id)
    async with SessionLocal() as db, db.begin():
        (await db.get(Attachment, ids[0])).extracted = {"kind": kind, **extracted}

    rows = await (_match_stock if kind == "stock" else _match_khata)(extracted.get("rows") or [])
    for r in rows:
        n = r.get("photo")
        r["photo_url"] = f"/api/uploads/{ids[n - 1]}" if isinstance(n, int) and 1 <= n <= len(ids) else None
    return {"kind": kind, "attachment_ids": ids, "photos": [f"/api/uploads/{i}" for i in ids], "rows": rows,
            "problems": problems}


def _covers(p: Product, said: str) -> bool:
    vocab = {w for n in [p.sku, p.name, *(p.aliases or [])] for w in _norm(n).split()}
    return all(w in vocab for w in _norm(said).split())


async def _match_stock(raw: list[dict]) -> list[dict]:
    async with SessionLocal() as db:
        products = list((await db.scalars(select(Product))).all())
        stock = {i.product_id: i.on_hand for i in (await db.scalars(
            select(Inventory).where(Inventory.location == get_settings().default_location))).all()}
    rows = []
    for r in raw:
        p, candidates = None, []
        for said in [r.get("name"), r.get("name_en")]:
            if not said:
                continue
            hit = resolve_from(products, str(said))
            # A register adds items the store never had ("Modak Flour" is not "Wheat Flour"):
            # take a match only if every word written is one of the product's own words.
            if hit.product and _covers(hit.product, str(said)):
                p = hit.product
                break
            candidates += [c for c in ([hit.product] if hit.product else []) + hit.candidates if c not in candidates]
        rows.append({
            "read": r.get("name"), "photo": r.get("photo"), "unsure": bool(r.get("unsure")),
            "quantity": _num(r.get("quantity")), "unit": (p.unit if p else r.get("unit")) or "piece",
            "rate": _num(r.get("rate")),
            "match": {"sku": p.sku, "name": p.name, "unit": p.unit, "stock_now": stock.get(p.id, 0)} if p else None,
            "candidates": [] if p else [{"sku": c.sku, "name": c.name} for c in candidates[:3]],
            "name": p.name if p else (r.get("name_en") or r.get("name")),
            "aliases": [] if p else [a for a in [r.get("name"), *(r.get("aliases_hi") or []), *(r.get("aliases_mr") or [])]
                                     if a and a != (r.get("name_en") or "")][:6],
        })
    return rows


async def _match_khata(raw: list[dict]) -> list[dict]:
    rows = []
    async with SessionLocal() as db:
        for r in raw:
            side = r.get("side") if r.get("side") in ("owes_us", "we_owe") else "owes_us"
            spoken = str(r.get("name_en") or r.get("name") or "")
            known, candidates = await (resolve_customer if side == "owes_us" else resolve_supplier)(db, spoken)
            rows.append({"read": r.get("name"), "photo": r.get("photo"), "unsure": bool(r.get("unsure")),
                         "party": known or spoken, "known": bool(known), "candidates": candidates,
                         "amount": _num(r.get("amount")), "side": side})
    return rows


# ---------------------------------------------------------------- saving the checked rows

class StockRow(BaseModel):
    sku: str | None = Field(None, description="An existing product; omit to create a new one.")
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field("piece", max_length=20)
    quantity: int = Field(ge=0, le=10_000_000)
    rate: Decimal | None = Field(None, ge=0, le=10_000_000)
    aliases: list[str] = Field(default_factory=list, max_length=12)


class KhataRow(BaseModel):
    party: str = Field(min_length=1, max_length=200)
    amount: Decimal = Field(gt=0, le=1_000_000_000)
    side: Literal["owes_us", "we_owe"]


class CommitIn(BaseModel):
    kind: Kind
    attachment_ids: list[int] = Field(default_factory=list, max_length=MAX_PHOTOS)
    stock: list[StockRow] = Field(default_factory=list, max_length=1000)
    khata: list[KhataRow] = Field(default_factory=list, max_length=1000)


def _new_sku(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^A-Z0-9]", "", name.upper())[:8] or "ITEM"
    sku, n = base, 2
    while sku in taken:
        sku, n = f"{base[:6]}{n}", n + 1
    taken.add(sku)
    return sku


async def commit(body: CommitIn, member: Member) -> dict:
    loc = get_settings().default_location
    created = updated = balances = 0
    async with SessionLocal() as db, db.begin():
        for aid in body.attachment_ids:  # only this store's photos (scoped), and only register photos
            a = await db.get(Attachment, aid)
            if not a or a.kind != "register":
                raise ImportError_("Those photos aren't from a register scan in this store.")
        if body.kind == "stock":
            products = {p.sku: p for p in (await db.scalars(select(Product))).all()}
            taken = set(products)
            for row in body.stock:
                p = products.get(row.sku) if row.sku else None
                if row.sku and not p:
                    raise ImportError_(f"No product {row.sku} in this store.")
                if p is None:
                    rate = row.rate or Decimal(0)
                    p = Product(sku=_new_sku(row.name, taken), name=row.name.strip(), unit=row.unit.strip() or "piece",
                                unit_price=rate, avg_cost=rate,
                                aliases=[a.strip() for a in row.aliases if a.strip()][:12])
                    db.add(p)
                    await db.flush()
                    products[p.sku] = p
                    created += 1
                else:
                    updated += 1
                    if row.rate and not p.avg_cost:
                        p.avg_cost = row.rate
                inv = await db.scalar(select(Inventory).where(Inventory.product_id == p.id, Inventory.location == loc)
                                      .with_for_update(of=Inventory))
                if inv is None:
                    inv = Inventory(product_id=p.id, location=loc, on_hand=0, reserved=0)
                    db.add(inv)
                # The register is the count on paper; goods already set aside for shipments stay set aside.
                inv.on_hand = max(row.quantity, inv.reserved or 0)
        else:
            for row in body.khata:
                owes_us = row.side == "owes_us"
                db.add(LedgerEntry(type="opening_due" if owes_us else "opening_payable", party=row.party.strip(),
                                   amount=row.amount, direction="debit" if owes_us else "credit",
                                   created_by=member.employee_id))
                balances += 1
        result = {"ok": True, "kind": body.kind, "products_created": created, "products_updated": updated,
                  "balances": balances}
        ev = AuditEvent(session_id="import", actor_id=member.employee_id, tool="import_register",
                        input={"kind": body.kind, "attachment_ids": body.attachment_ids,
                               "rows": len(body.stock) + len(body.khata)},
                        result=result, status="ok")
        db.add(ev)
        await db.flush()
        event_id, at = ev.id, ev.created_at
    events.publish({"type": "activity", "id": event_id, "at": at, "session_id": "import",
                    "employee_id": member.employee_id, "tool": "import_register",
                    "args": {"kind": body.kind}, "result": result, "status": "ok"})
    return result

