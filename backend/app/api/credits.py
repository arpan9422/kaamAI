"""The store's AI credits, for the desk. Buying credits online comes later (Razorpay)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app import credits
from app.auth import User, current_user, manager_only

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
Manager = Annotated[User, Depends(manager_only)]


@router.get("/credits")
async def store_credits(user: Manager) -> dict:
    return {**await credits.summary(user.store_id), "can_buy": False,
            "buy_note": "Online payments are coming soon. Contact us to top up."}


@router.get("/credits/balance")
async def credits_balance(user: Annotated[User, Depends(current_user)]) -> dict:
    """Anyone in the store: is AI available right now? (The floor screen asks before a call.)"""
    return (await credits.balance(user.store_id)).as_dict()
