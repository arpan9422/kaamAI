"""Entity resolution: what people say on the floor ("chawal", "parle wala",
"तांदूळ") -> one Product."""

from dataclasses import dataclass, field

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product

RESOLVED_SCORE = 85
MIN_MARGIN = 8
CANDIDATE_SCORE = 60


@dataclass
class Resolution:
    product: Product | None = None
    candidates: list[Product] = field(default_factory=list)

    @property
    def ambiguous(self) -> bool:
        return self.product is None and bool(self.candidates)


def _norm(s: str) -> str:
    return " ".join(s.lower().strip().split())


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
    return Resolution(candidates=[p for s, p in ranked[:3] if s >= CANDIDATE_SCORE])


async def resolve_product(db: AsyncSession, spoken: str) -> Resolution:
    products = list((await db.scalars(select(Product))).all())
    return resolve_from(products, spoken)
