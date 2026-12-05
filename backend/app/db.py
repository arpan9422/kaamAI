from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_s = get_settings()
engine = create_async_engine(_s.database_url, pool_pre_ping=True, pool_size=_s.db_pool_size,
                             max_overflow=_s.db_max_overflow, pool_recycle=1800)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
