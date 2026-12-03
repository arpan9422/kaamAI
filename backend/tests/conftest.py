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
async def fresh_data():
    from seed.seed import seed

    await seed(history=False, sops=False)


@pytest.fixture
async def ctx():
    from app.session_state import SessionState
    from app.tools import ToolContext

    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(employee_id=1)
    heard = {"text": ""}
    c = ToolContext(session_id=state.session_id, employee_id=1, state=state,
                    user_utterance=lambda: heard["text"])
    c.extra["heard"] = heard
    return c


async def user_says(ctx, text: str) -> None:
    """Simulate the employee's next spoken turn."""
    await ctx.state.next_turn()
    ctx.extra["heard"]["text"] = text


def as_user(employee_id: int):
    """An HTTP client signed in as this employee (1 = Ramesh, 2 = Sunita, 3 = Anil, manager)."""
    import httpx

    from app.auth import User, make_token
    from app.main import app

    role = "manager" if employee_id == 3 else "employee"
    token = make_token(User(id=employee_id, name="", role=role))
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
