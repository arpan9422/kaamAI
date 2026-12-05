"""Smart reorder: what to buy, from whom, and why.

The numbers come from our own records, in code: sales over the last 28 days, stock on
hand, what is already on order, the last supplier and rate, and the store's lead time.
The base quantity covers the lead time plus two weeks.

Gemini then looks at that table with a festival calendar, the store's city and Google
Search, and may raise or lower a quantity with a one-line reason ("Ganpati in 9 days").
Its change is clamped to between none and twice the base, so it can't invent a big order.
A person approves each purchase order; sending it to the supplier is theirs to do."""

import asyncio
import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import yaml
from google.genai import types
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import credits, llm
from app.config import get_settings
from app.models import Inventory, Product, Purchase, PurchaseOrder, PurchaseOrderLine, Shipment, ShipmentItem, Store
from app.pnl import IST

log = logging.getLogger(__name__)

WINDOW_DAYS = 28
COVER_DAYS = 14
DEFAULT_LEAD_DAYS = 3
FESTIVALS_FILE = Path(__file__).resolve().parent / "rules" / "festivals.yaml"
AI_CACHE_SECONDS = 6 * 3600
_ai_cache: dict[int, tuple[float, dict]] = {}


class GeminiUnavailable(RuntimeError):
    pass


@dataclass
class Line:
    product: Product
    sold: int
    per_day: float
    available: int
    on_order: int
    days_left: float | None
    supplier: str | None
    rate: Decimal | None
    base: int

    def as_dict(self) -> dict:
        p = self.product
        return {"sku": p.sku, "name": p.name, "unit": p.unit, "sold_28d": self.sold,
                "per_day": round(self.per_day, 1), "available": self.available, "on_order": self.on_order,
                "days_left": None if self.days_left is None else round(self.days_left, 1),
                "supplier": self.supplier, "rate": str(self.rate) if self.rate is not None else None,
                "base": self.base, "quantity": self.base, "reason": None, "sources": []}


async def lead_days(db: AsyncSession, store_id: int) -> int:
    s = await db.get(Store, store_id)
    try:
        return max(1, min(60, int((s.settings or {}).get("lead_time_days") or DEFAULT_LEAD_DAYS)))
    except (TypeError, ValueError):
        return DEFAULT_LEAD_DAYS


async def base_lines(db: AsyncSession, store_id: int, now: datetime | None = None) -> tuple[list[Line], int]:
    """Every product that sold in the window, with its base reorder quantity."""
    now = now or datetime.now(UTC)
    lead = await lead_days(db, store_id)
    start = now - timedelta(days=WINDOW_DAYS)
    sold = dict((await db.execute(
        select(ShipmentItem.product_id, func.sum(ShipmentItem.quantity)).join(Shipment)
        .where(Shipment.dispatched_at >= start, Shipment.status != "cancelled")
        .group_by(ShipmentItem.product_id))).all())
    available = dict((await db.execute(
        select(Inventory.product_id, func.sum(Inventory.on_hand - Inventory.reserved))
        .group_by(Inventory.product_id))).all())
    on_order = dict((await db.execute(
        select(PurchaseOrderLine.product_id, func.sum(PurchaseOrderLine.quantity)).join(PurchaseOrder)
        .where(PurchaseOrder.status.in_(["draft", "sent"])).group_by(PurchaseOrderLine.product_id))).all())
    last: dict[int, Purchase] = {}
    for pur in (await db.scalars(select(Purchase).where(Purchase.reversed_at.is_(None))
                                 .order_by(Purchase.created_at))).all():
        last[pur.product_id] = pur
    products = {p.id: p for p in (await db.scalars(select(Product))).all()}

    lines = []
    for pid, qty in sold.items():
        p = products.get(pid)
        if not p or not qty:
            continue
        per_day = float(qty) / WINDOW_DAYS
        have = int(available.get(pid) or 0)
        coming = int(on_order.get(pid) or 0)
        need = per_day * (lead + COVER_DAYS) - have - coming
        pur = last.get(pid)
        lines.append(Line(product=p, sold=int(qty), per_day=per_day, available=have, on_order=coming,
                          days_left=(have / per_day) if per_day else None,
                          supplier=pur.supplier if pur else None, rate=pur.unit_cost if pur else None,
                          base=max(0, math.ceil(need))))
    lines.sort(key=lambda ln: (ln.days_left if ln.days_left is not None else 1e9))
    return lines, lead


def festivals(today: date, days: int = 60) -> list[dict]:
    try:
        rows = yaml.safe_load(FESTIVALS_FILE.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return []
    out = []
    for f in rows:
        d = f.get("date")
        d = d if isinstance(d, date) else date.fromisoformat(str(d))
        if 0 <= (d - today).days <= days:
            out.append({"name": f["name"], "date": d.isoformat(), "in_days": (d - today).days, "goods": f.get("goods", "")})
    return out


PROMPT = """You help a small Indian wholesale / kirana warehouse in {city} decide what to reorder.
Today is {today}. Suppliers take about {lead} days to deliver; the base quantity below covers
that plus two weeks at the last 28 days' sales rate, minus stock and what is already on order.

Upcoming festivals and seasons (dates approximate; check them):
{festivals}

Products (JSON):
{table}

For each product where the coming weeks will likely sell noticeably MORE or LESS than the last
28 days (a festival, wedding season, monsoon, local event in {city}, a known price change),
return an adjusted quantity and one short reason a shopkeeper understands, with the number
that drove it (e.g. "Ganesh Chaturthi in 9 days: modak flour sells about double").
{search}Leave out
products that need no change. Quantities are whole units of the product's unit. Never more than
twice the base quantity. Answer only with JSON: {{"adjustments": [{{"sku": "...", "quantity": 0, "reason": "..."}}]}}"""


SEARCH_LINE = "Use Google Search to check festival dates and any recent price news for these goods in India. "


async def ask_gemini(table: list[dict], city: str, today: date, lead: int) -> tuple[list[dict], list[dict], str]:
    """(adjustments, sources, model). Tests replace this."""
    if not get_settings().gemini_api_key:
        raise GeminiUnavailable("GEMINI_API_KEY is not set.")
    fest = festivals(today)
    prompt = PROMPT.format(search="{search}", city=city or "India", today=today.isoformat(), lead=lead,
                           festivals="\n".join(f"- {f['name']}: {f['date']} (in {f['in_days']} days): {f['goods']}"
                                               for f in fest) or "- none in the next 60 days",
                           table=json.dumps(table, ensure_ascii=False))
    search = [types.Tool(google_search=types.GoogleSearch())]
    try:
        # With Google Search first; skipped for a while once search is out of quota.
        answer = await llm.generate("reason", [prompt.replace("{search}", SEARCH_LINE)], tools=search,
                                    temperature=0.2, timeout=45, skip_cooling=True)
    except llm.LLMUnavailable:
        try:  # the same question with only our festival calendar
            answer = await llm.generate("reason", [prompt.replace("{search}", "")], temperature=0.2, timeout=45)
        except llm.LLMUnavailable as e:
            log.warning("reorder: no model answered (%s)", e)
            raise GeminiUnavailable(str(e)) from e
    text = answer.text
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if start >= 0 else {}
    except json.JSONDecodeError:
        data = {}
    sources = []
    resp = answer.response
    meta = resp.candidates[0].grounding_metadata if resp.candidates else None
    for chunk in (meta.grounding_chunks if meta and meta.grounding_chunks else [])[:4]:
        if chunk.web and chunk.web.uri:
            sources.append({"title": chunk.web.title or chunk.web.uri, "url": chunk.web.uri})
    return list(data.get("adjustments") or []), sources, answer.model


CHUNK_ROWS = 25


def _chunks(rows: list[dict]) -> list[list[dict]]:
    """Big tables go to Gemini in parts, one supplier's goods kept together."""
    if len(rows) <= CHUNK_ROWS:
        return [rows]
    by_supplier: dict[str, list[dict]] = {}
    for r in rows:
        by_supplier.setdefault(r["supplier"] or "", []).append(r)
    parts: list[list[dict]] = [[]]
    for group in by_supplier.values():
        if parts[-1] and len(parts[-1]) + len(group) > CHUNK_ROWS:
            parts.append([])
        parts[-1].extend(group)
    return parts


async def ask_in_parallel(rows: list[dict], city: str, today: date, lead: int) -> tuple[list[dict], list[dict], list[str]]:
    """Ask about each part at the same time (at most 3 at once); merge what came back."""
    gate = asyncio.Semaphore(3)

    async def one(part: list[dict]):
        async with gate:
            return await ask_gemini(part, city, today, lead)

    results = await asyncio.gather(*(one(p) for p in _chunks(rows)), return_exceptions=True)
    answered = [r for r in results if not isinstance(r, BaseException)]
    if not answered:
        raise GeminiUnavailable(str(results[0]))
    adjustments, sources, models = [], [], []
    for adj, src, *model in answered:
        adjustments += adj
        sources += [x for x in src if x not in sources]
        models += [m for m in model if m and m not in models]
    return adjustments, sources[:6], models


def apply_adjustments(rows: list[dict], adjustments: list[dict]) -> None:
    """Gemini may change a quantity, never beyond 0..2x the base (at least 1 unit of room)."""
    by_sku = {r["sku"]: r for r in rows}
    for a in adjustments:
        r = by_sku.get(str(a.get("sku")))
        if not r or a.get("quantity") is None:
            continue
        try:
            q = int(round(float(a["quantity"])))
        except (TypeError, ValueError):
            continue
        r["quantity"] = max(0, min(q, max(2 * r["base"], 1) if r["base"] else 2 * math.ceil(r["per_day"] * 7)))
        if a.get("reason"):
            r["reason"] = str(a["reason"])[:240]


async def suggestions(db: AsyncSession, store_id: int, *, ai: bool = True, refresh: bool = False,
                      now: datetime | None = None, employee_id: int | None = None) -> dict:
    """The reorder list. With `ai`, Gemini adjusts it for festivals and prices; a Gemini look
    from the last few hours is reused (it costs credits) unless `refresh` asks for a new one."""
    lines, lead = await base_lines(db, store_id, now)
    rows = [ln.as_dict() for ln in lines]
    store = await db.get(Store, store_id)
    sources: list[dict] = []
    used_ai, ai_problem, models = False, None, []
    cached = _ai_cache.get(store_id)
    fresh = cached is not None and time.time() - cached[0] < AI_CACHE_SECONDS
    if ai and rows and (refresh or not fresh):
        today = (now or datetime.now(UTC)).astimezone(IST).date()
        try:
            await credits.ensure(store_id)
            adjustments, sources, models = await ask_in_parallel(rows, store.city or "", today, lead)
            apply_adjustments(rows, adjustments)
            used_ai = True
            await credits.spend(store_id, "reorder_plan", employee_id=employee_id, meta={"models": models})
        except credits.CreditsPaused as e:
            ai_problem = f"{e} These numbers are from sales and stock only."
        except GeminiUnavailable:
            ai_problem = "Gemini is busy right now, so these numbers are from sales and stock only. Try again in a few minutes."
    elif fresh:
        # Reuse the last Gemini look (voice asks often, and the page opens often).
        by_sku = {r["sku"]: r for r in cached[1]["rows"]}
        for r in rows:
            c = by_sku.get(r["sku"])
            if c and c.get("reason") and c["base"] == r["base"]:
                r["quantity"], r["reason"] = c["quantity"], c["reason"]
        used_ai = True
        models = cached[1].get("models") or []
        sources = cached[1].get("sources") or []
    for r in rows:
        if not r["reason"] and r["quantity"]:
            r["reason"] = (f"Sells about {r['per_day']} a day; {r['available']} left"
                           + (f", {r['on_order']} on order" if r["on_order"] else "")
                           + f", lasting {r['days_left']} days.")
    wanted = [r for r in rows if r["quantity"] > 0]
    groups: dict[str, list[dict]] = {}
    for r in wanted:
        groups.setdefault(r["supplier"] or "No supplier yet", []).append(r)
    result = {"lead_time_days": lead, "window_days": WINDOW_DAYS, "cover_days": COVER_DAYS, "ai": used_ai,
              "ai_problem": ai_problem, "models": models, "sources": sources, "rows": rows,
              "groups": [{"supplier": k, "lines": v,
                          "value": str(sum((Decimal(x["rate"]) * x["quantity"] for x in v if x["rate"]), Decimal(0)))}
                         for k, v in groups.items()]}
    if used_ai and ai and (refresh or not fresh):
        _ai_cache[store_id] = (time.time(), result)
    return result


def order_text(po: PurchaseOrder, store: Store) -> str:
    """What the person sends to the supplier (WhatsApp, SMS, a call)."""
    lines = [f"Purchase order #{po.id} from {store.name}" + (f", {store.city}" if store.city else ""),
             f"To: {po.supplier}", ""]
    for i, ln in enumerate(po.lines, 1):
        rate = f" @ Rs {ln.rate:g}" if ln.rate else ""
        lines.append(f"{i}. {ln.product.name}: {ln.quantity} {ln.product.unit}{rate}")
    if po.note:
        lines += ["", po.note]
    lines += ["", "Please confirm the delivery date."]
    return "\n".join(lines)
