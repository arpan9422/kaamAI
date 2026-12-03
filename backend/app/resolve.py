"""Entity resolution: what people say on the floor ("chawal", "parle wala",
"तांदूळ") -> one Product."""

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product

RESOLVED_SCORE = 85
MIN_MARGIN = 8
CANDIDATE_SCORE = 60
SIZE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|g|gm|gms|gram|grams|l|ltr|litre|liter|ml|pcs|pc)\b")
CLEAR_WINNER_SCORE = 78
CLEAR_WINNER_MARGIN = 12


@dataclass
class Resolution:
    product: Product | None = None
    candidates: list[Product] = field(default_factory=list)

    @property
    def ambiguous(self) -> bool:
        return self.product is None and bool(self.candidates)


def _norm(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"(\d)([a-z])", r"\1 \2", s)  # "25kg" -> "25 kg" (bills write it both ways)
    s = re.sub(r"[-_/(),.]+", " ", s)
    # Pack sizes ("25 kg", "500 g", "15 ltr") appear on most names and on bills; they
    # don't tell products apart here, so they only add noise to matching.
    s = SIZE.sub(" ", s)
    return " ".join(s.split())


def resolve_from(products: list[Product], spoken: str) -> Resolution:
    query = _norm(spoken)
    if not query:
        return Resolution()

    names: list[str] = []
    owners: list[Product] = []
    for p in products:
        for n in [p.sku, p.name, *(p.aliases or [])]:
            names.append(_norm(n))
            owners.append(p)

    exact = {owners[i].id: owners[i] for i, n in enumerate(names) if n == query}
    if len(exact) == 1:
        return Resolution(product=next(iter(exact.values())))

    # Best score per product across all of its names.
    best: dict[int, tuple[float, Product]] = {}
    for name, score, idx in process.extract(query, names, scorer=fuzz.WRatio, limit=None):
        # A short alias ("tel") partially matches many phrases; prefer names
        # that cover more of what was said ("sarson tel" for "sarson ka tel").
        coverage = min(len(name), len(query)) / max(len(name), len(query))
        score *= 0.85 + 0.15 * coverage
        p = owners[idx]
        if score > best.get(p.id, (0, p))[0]:
            best[p.id] = (score, p)
    ranked = sorted(best.values(), key=lambda t: t[0], reverse=True)
    if not ranked:
        return Resolution()

    top_score, top = ranked[0]
    second = ranked[1][0] if len(ranked) > 1 else 0
    if top_score >= RESOLVED_SCORE and top_score - second >= MIN_MARGIN:
        return Resolution(product=top)
    if top_score >= CLEAR_WINNER_SCORE and top_score - second >= CLEAR_WINNER_MARGIN:
        # e.g. "Tur Dal 25kg" on a bill: pack size lowers the score, but no other product is close.
        return Resolution(product=top)
    if top_score >= RESOLVED_SCORE and len(ranked) > 1:
        # Near-tie ("Basmati Rice 25kg" vs Basmati / Sona Masoori rice): decide on the
        # words that differ, scored by how many of the query's words each name has.
        words = set(query.split())
        def overlap(p: Product) -> int:
            vocab = {w for n in [p.name, *(p.aliases or [])] for w in _norm(n).split()}
            return len(words & vocab)
        contenders = [p for s, p in ranked if top_score - s < MIN_MARGIN]
        scored = sorted(((overlap(p), p) for p in contenders), key=lambda t: t[0], reverse=True)
        if len(scored) == 1 or scored[0][0] > scored[1][0]:
            return Resolution(product=scored[0][1])
    return Resolution(candidates=[p for s, p in ranked[:3] if s >= CANDIDATE_SCORE])


async def resolve_product(db: AsyncSession, spoken: str) -> Resolution:
    products = list((await db.scalars(select(Product))).all())
    return resolve_from(products, spoken)
