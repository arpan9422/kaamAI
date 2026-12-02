import os

from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  (registers tables)
from app.config import get_settings
from app.db import Base

url = (os.environ.get("MIGRATE_DATABASE_URL") or get_settings().database_url).replace("+asyncpg", "+psycopg")


def run() -> None:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
