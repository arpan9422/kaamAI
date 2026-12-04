import os
import subprocess
import sys
import uuid
from pathlib import Path

# Point the app at the test database / redis db before anything imports it.
os.environ["DATABASE_URL"] = "postgresql+asyncpg://kaam:kaam@localhost:5433/kaamai_test"
os.environ["REDIS_URL"] = "redis://localhost:6380/15"
os.environ["STRICT_CONFIRM"] = "true"

import pytest  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrate():
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
                   env={**os.environ})


@pytest.fixture(autouse=True)
def in_store_1():
    """Tests act in the demo store unless they say otherwise (store_scope(2))."""
    from app.tenancy import set_store

    set_store(1)


@pytest.fixture(autouse=True)
async def fresh_data(in_store_1):
    from app.tenancy import set_store
    from seed.seed import seed

    await seed(history=False, sops=False)
    set_store(1)


@pytest.fixture
async def ctx():
    from app.session_state import SessionState
    from app.tools import ToolContext

    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(employee_id=1)
    heard = {"text": ""}
    from app.auth import load_member
    from app.db import SessionLocal

    async with SessionLocal() as db:
        member = await load_member(db, 1)
    c = ToolContext(session_id=state.session_id, employee_id=1, state=state,
                    user_utterance=lambda: heard["text"], member=member)
    c.extra["heard"] = heard
    return c


async def user_says(ctx, text: str) -> None:
    """Simulate the employee's next spoken turn."""
    await ctx.state.next_turn()
    ctx.extra["heard"]["text"] = text


def as_user(employee_id: int, store_id: int = 1):
    """An HTTP client signed in as this person in a store (store 1: 1 = Ramesh, 2 = Sunita,
    3 = Anil the owner, 4 = Kavita a manager; store 2: see seed.STORE2_PEOPLE)."""
    import httpx

    from app.auth import make_token
    from app.main import app

    token = make_token(employee_id, store_id)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
async def api():
    async with as_user(1) as c:
        yield c


@pytest.fixture
async def mgr_api():
    async with as_user(3) as c:
        yield c


async def member(employee_id: int, store_id: int = 1):
    """This person's membership in a store, as the app sees them."""
    from app.auth import load_member
    from app.db import SessionLocal
    from app.tenancy import store_scope

    with store_scope(store_id):
        async with SessionLocal() as db:
            return await load_member(db, employee_id)
