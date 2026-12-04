"""Which store a request belongs to, and the guard that keeps stores apart.

Every business table (products, orders, shipments, ledger...) carries `store_id` through
the `StoreScoped` mixin. Instead of trusting each of the many queries to remember a
`WHERE store_id = ...`, the store is held in a context variable for the request (or voice
session) and SQLAlchemy adds the filter to every ORM SELECT, UPDATE and DELETE that
touches a store-scoped table. New rows get the store automatically.

It fails closed: touching a store-scoped table with no store set raises, unless the code
says explicitly that it works across stores (`unscoped()`: seeding, migrations, admin).
"""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from sqlalchemy import ForeignKey, event
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

_store: ContextVar[int | None] = ContextVar("kaam_store", default=None)
_unscoped: ContextVar[bool] = ContextVar("kaam_unscoped", default=False)


class NoStoreError(RuntimeError):
    """A store-scoped table was used without a store: a bug, never a user error."""


def current_store_id() -> int:
    sid = _store.get()
    if sid is None:
        raise NoStoreError("No store is set for this request.")
    return sid


def store_or_none() -> int | None:
    return _store.get()


def set_store(store_id: int | None) -> None:
    """For the rest of this task (request, voice session); child tasks inherit it."""
    _store.set(store_id)


@contextmanager
def store_scope(store_id: int) -> Iterator[None]:
    token = _store.set(store_id)
    try:
        yield
    finally:
        _store.reset(token)


@contextmanager
def unscoped() -> Iterator[None]:
    """Work across all stores (seed, migrations, cross-store admin). Use sparingly."""
    token = _unscoped.set(True)
    try:
        yield
    finally:
        _unscoped.reset(token)


def _default_store() -> int:
    return current_store_id()


class StoreScoped:
    """Mixin for tables whose rows belong to one store."""

    @declared_attr
    def store_id(cls) -> Mapped[int]:  # noqa: N805
        return mapped_column(ForeignKey("stores.id"), index=True, default=_default_store)


@event.listens_for(Session, "do_orm_execute")
def _scope_to_store(state) -> None:
    if not (state.is_select or state.is_update or state.is_delete) or _unscoped.get():
        return
    if not (any(issubclass(m.class_, StoreScoped) for m in state.all_mappers) or _touches_scoped(state)):
        return
    sid = _store.get()
    if sid is None:
        raise NoStoreError("Query on store data without a store set.")
    state.statement = state.statement.options(
        with_loader_criteria(StoreScoped, lambda cls: cls.store_id == sid, include_aliases=True))


def _touches_scoped(state) -> bool:
    # all_mappers misses entities that only appear in joins or column expressions; look there too.
    try:
        froms = state.statement.get_final_froms()
    except AttributeError:
        return False
    for f in froms:
        for t in getattr(f, "_from_objects", [f]):
            name = getattr(t, "name", None)
            if name in SCOPED_TABLES:
                return True
    return False


SCOPED_TABLES: set[str] = set()  # filled by models.py after the classes exist
