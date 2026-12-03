"""SOP knowledge base: split documents into passages, embed them with Gemini,
and find the passages that answer a question. Answers must come from these
passages, with the source named; if nothing is close enough, say so."""

import io
import logging
import math
import re
from dataclasses import dataclass

from google import genai
from google.genai import types
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Document, DocumentChunk

log = logging.getLogger(__name__)

EMBED_DIM = 768
MAX_CHARS = 900          # passage size: a section, or part of a long one
MIN_SCORE = 0.58         # below this, treat as "not in the SOPs"; above it the agent still checks relevance


@dataclass
class Passage:
    section: str | None
    text: str


# ---------------------------------------------------------------- reading documents

def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n\n".join((page.extract_text() or "") for page in PdfReader(io.BytesIO(data)).pages)


def split_passages(text: str) -> tuple[str | None, list[Passage]]:
    """Markdown-aware: '# Title', '## Section'. Plain text falls back to paragraphs."""
    title = None
    passages: list[Passage] = []
    section: str | None = None
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        buf.clear()
        while body:
            if len(body) <= MAX_CHARS:
                passages.append(Passage(section, body))
                break
            cut = body.rfind(". ", 0, MAX_CHARS)
            cut = cut + 1 if cut > MAX_CHARS // 2 else MAX_CHARS
            passages.append(Passage(section, body[:cut].strip()))
            body = body[cut:].strip()

    for line in text.splitlines():
        if m := re.match(r"^#\s+(.+)", line):
            title = title or m.group(1).strip()
        elif m := re.match(r"^#{2,4}\s+(.+)", line):
            flush()
            section = m.group(1).strip()
        elif not line.strip() and section is None and buf:
            flush()  # plain text: paragraph boundaries
        else:
            buf.append(line)
    flush()
    return title, [p for p in passages if len(p.text) > 20]


# ---------------------------------------------------------------- embeddings

async def embed(texts: list[str], task: str) -> list[list[float]]:
    """task: RETRIEVAL_DOCUMENT for passages, RETRIEVAL_QUERY for questions."""
    s = get_settings()
    if not s.gemini_api_key:
        raise RuntimeError("SOP search needs GEMINI_API_KEY on the server.")
    client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta"))
    out: list[list[float]] = []
    for i in range(0, len(texts), 50):
        resp = await client.aio.models.embed_content(
            model=s.gemini_embedding_model, contents=texts[i:i + 50],
            config=types.EmbedContentConfig(task_type=task, output_dimensionality=EMBED_DIM))
        out.extend(_unit(e.values) for e in resp.embeddings)
    return out


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


# Tests swap this for a deterministic fake.
embedder = embed


# ---------------------------------------------------------------- ingest and search

def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:100] or "document"


async def ingest(db: AsyncSession, *, text: str, filename: str, uploaded_by: int | None = None,
                 title: str | None = None) -> Document:
    found_title, passages = split_passages(text)
    title = title or found_title or filename.rsplit(".", 1)[0].replace("-", " ").title()
    if not passages:
        raise ValueError("No readable text in that document.")
    slug = slugify(filename.rsplit(".", 1)[0])
    vectors = await embedder([f"{title}. {p.section or ''}\n{p.text}" for p in passages], "RETRIEVAL_DOCUMENT")

    # Re-uploading the same file replaces it.
    await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == slug))
    doc = await db.scalar(select(Document).where(Document.slug == slug))
    if doc is None:
        doc = Document(slug=slug, title=title, filename=filename, uploaded_by=uploaded_by)
        db.add(doc)
    doc.title, doc.chunks = title, len(passages)
    db.add_all(DocumentChunk(doc_id=slug, source=title, section=p.section, text=p.text, embedding=v)
               for p, v in zip(passages, vectors))
    await db.flush()
    return doc


async def search(db: AsyncSession, question: str, k: int = 3) -> list[dict]:
    [q] = await embedder([question], "RETRIEVAL_QUERY")
    rows = (await db.scalars(select(DocumentChunk).where(DocumentChunk.embedding.is_not(None)))).all()
    scored = sorted(((sum(a * b for a, b in zip(q, c.embedding)), c) for c in rows),
                    key=lambda t: t[0], reverse=True)
    return [{"score": round(score, 3), "source": c.source, "section": c.section, "text": c.text, "doc": c.doc_id}
            for score, c in scored[:k]]
