"""Bill photos: store the upload, and read it with Gemini into supplier, bill
number and line items, each matched to one of our products. The result only
prefills the receive form; nothing is saved until the employee confirms."""

import json
import logging
import uuid
from pathlib import Path

from google.genai import types
from sqlalchemy import select

from app import credits, llm
from app.config import BACKEND_DIR, get_settings
from app.db import SessionLocal
from app.models import Attachment, Product
from app.resolve import resolve_from
from app.tenancy import store_or_none
from app.tools.purchases import resolve_supplier

log = logging.getLogger(__name__)

ALLOWED = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic",
           "application/pdf": ".pdf"}
MAX_BYTES = 10 * 1024 * 1024


class BillError(Exception):
    pass


def upload_dir() -> Path:
    d = Path(get_settings().upload_dir)
    d = d if d.is_absolute() else BACKEND_DIR / d
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_file(data: bytes, mime: str) -> str:
    """Check and write an upload; returns the stored file name."""
    if mime not in ALLOWED:
        raise BillError("Upload a photo (JPG, PNG, WEBP, HEIC) or a PDF of the bill.")
    if len(data) > MAX_BYTES:
        raise BillError("That file is over 10 MB. Take the photo again at a lower size.")
    if not data:
        raise BillError("The file is empty.")
    name = f"{uuid.uuid4().hex}{ALLOWED[mime]}"
    (upload_dir() / name).write_bytes(data)
    return name


async def save_upload(data: bytes, mime: str, employee_id: int | None, kind: str = "bill") -> Attachment:
    name = store_file(data, mime)
    async with SessionLocal() as db, db.begin():
        a = Attachment(kind=kind, path=name, mime=mime, size=len(data), uploaded_by=employee_id)
        db.add(a)
        await db.flush()
        return a


def attachment_file(a: Attachment) -> Path:
    path = (upload_dir() / a.path).resolve()
    if upload_dir().resolve() not in path.parents:
        raise BillError("Invalid attachment path.")
    return path


PROMPT = """This is a photo of a supplier's bill (invoice / challan) from an Indian wholesale
or FMCG distributor. It may be printed or handwritten, in English, Hindi or Marathi.
Read it and return:
- supplier: the seller's business name
- bill_no: the bill / invoice number
- bill_date: the date as written
- items: every line item with name (as written), quantity, unit (bag, carton, tin, box, kg...),
  rate (price per unit in rupees) and amount (line total in rupees)
- total: the bill's grand total in rupees
Numbers must be plain numbers without commas or the rupee sign. Leave out anything you cannot
read; never guess or invent an item."""

SCHEMA = {
    "type": "object",
    "properties": {
        "supplier": {"type": "string"},
        "bill_no": {"type": "string"},
        "bill_date": {"type": "string"},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "quantity": {"type": "number"}, "unit": {"type": "string"},
            "rate": {"type": "number"}, "amount": {"type": "number"}}, "required": ["name", "quantity"]}},
        "total": {"type": "number"},
    },
    "required": ["items"],
}


async def ask_images(images: list[tuple[bytes, str]], prompt: str, schema: dict,
                     busy: str = "Photo reading is busy right now. Try again in a minute.") -> dict:
    """Send photos and a prompt to the vision models and get JSON back in `schema`.
    Busy or rate-limited models fall through to the next one in the list (app/llm.py)."""
    if not get_settings().gemini_api_key:
        raise BillError("Reading photos needs GEMINI_API_KEY on the server.")
    parts = [types.Part.from_bytes(data=d, mime_type=m) for d, m in images]
    try:
        answer = await llm.generate("vision", [*parts, prompt], schema=schema, timeout=90)
    except llm.LLMUnavailable as e:
        raise BillError(busy) from e
    return parse_json(answer.text)


def parse_json(text: str) -> dict:
    try:
        return json.loads(text or "{}")
    except json.JSONDecodeError as e:
        raise BillError("Could not read that photo. Try a clearer, straight photo.") from e


async def read_bill_image(data: bytes, mime: str) -> dict:
    return await ask_images([(data, mime)], PROMPT, SCHEMA,
                            busy="Bill reading is busy right now. Fill the form by hand or try again in a minute.")


async def match_bill(extracted: dict) -> dict:
    """Map what was read to our products and known suppliers."""
    async with SessionLocal() as db:
        products = list((await db.scalars(select(Product))).all())
        supplier, supplier_candidates = (await resolve_supplier(db, extracted["supplier"])
                                         if extracted.get("supplier") else (None, []))
    items = []
    for it in extracted.get("items") or []:
        res = resolve_from(products, str(it.get("name", "")))
        qty = it.get("quantity")
        rate = it.get("rate")
        if rate is None and it.get("amount") and qty:
            rate = round(float(it["amount"]) / float(qty), 2)
        items.append({
            "name": it.get("name"), "quantity": int(qty) if qty and float(qty).is_integer() else qty,
            "unit": it.get("unit"), "rate": rate, "amount": it.get("amount"),
            "match": {"sku": res.product.sku, "name": res.product.name, "unit": res.product.unit} if res.product else None,
            "candidates": [{"sku": p.sku, "name": p.name} for p in res.candidates],
        })
    return {"supplier": supplier or extracted.get("supplier"), "supplier_known": bool(supplier),
            "supplier_candidates": supplier_candidates, "bill_no": extracted.get("bill_no"),
            "bill_date": extracted.get("bill_date"), "total": extracted.get("total"), "items": items}


async def scan_attachment(attachment_id: int, reader=read_bill_image, employee_id: int | None = None) -> dict:
    await credits.ensure(store_or_none())
    async with SessionLocal() as db:
        a = await db.get(Attachment, attachment_id)
        if not a:
            raise BillError("No such bill photo.")
        data, mime = attachment_file(a).read_bytes(), a.mime
    extracted = await reader(data, mime)
    await credits.spend(store_or_none(), "bill_scan", employee_id=employee_id)
    async with SessionLocal() as db, db.begin():
        (await db.get(Attachment, attachment_id)).extracted = extracted
    return {"attachment_id": attachment_id, **await match_bill(extracted)}
