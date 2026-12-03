"""search_sops: answer policy questions only from the company's SOPs, citing them."""

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app import knowledge
from app.tools.registry import ToolContext, tool


class SearchSopsIn(BaseModel):
    question: str = Field(description="The policy question, in any language, e.g. 'damaged carton aaya toh kya karna hai'.")


@tool("search_sops",
      "Look up company SOPs / policies (damaged goods, dispatch rules, cash handling, receiving, safety). "
      "Answer only from the passages returned and name the source.",
      SearchSopsIn, "low")
async def search_sops(ctx: ToolContext, db: AsyncSession, args: SearchSopsIn) -> dict:
    hits = await knowledge.search(db, args.question, k=3)
    good = [h for h in hits if h["score"] >= knowledge.MIN_SCORE]
    if not good:
        return {"ok": True, "found": False,
                "instruction": "The SOPs do not cover this. Say so plainly and suggest asking the manager. "
                               "Do not answer from general knowledge."}
    return {"ok": True, "found": True, "passages": good,
            "instruction": "First check whether these passages actually answer the question. If they do not "
                           "(they are only on a related topic), say the SOPs do not cover it and suggest asking the "
                           "manager. If they do, answer briefly from them only, in the employee's language, and say "
                           "which SOP and section it comes from (e.g. 'Damaged Goods SOP, section 1')."}
