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

    await seed()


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
