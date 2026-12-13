"""Database engine and session management (SQLAlchemy 2.0, synchronous psycopg 3 driver)."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    # connect_timeout: fail fast instead of hanging when the host is unreachable (e.g. "localhost" resolving to an
    # IPv6 address the Docker port forward does not answer on Windows - use 127.0.0.1 there).
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=10,
        pool_timeout=15,
        connect_args={"connect_timeout": 10},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)


class DBSessionMiddleware:
    """Owns the per-request session and always closes it.

    A `yield` dependency is not enough: when the client disconnects mid-request (a closed tab, an aborted poll),
    the request task is cancelled and the generator's `finally` never runs, so the pooled connection leaks.
    After 20 leaks every request waits 30 s for a connection. This pure ASGI middleware's `finally` runs on
    cancellation too. Closing rolls back anything that was not committed.
    """

    def __init__(self, app):  # noqa: ANN001
        self.app = app

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        holder: dict[str, Session] = {}
        scope.setdefault("state", {})["db_holder"] = holder
        try:
            await self.app(scope, receive, send)
        finally:
            session = holder.pop("session", None)
            if session is not None:
                import anyio

                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(session.close)


def get_db(request: Request) -> Session:
    """FastAPI dependency: the request's session (created lazily, closed by DBSessionMiddleware)."""
    holder = request.scope.get("state", {}).get("db_holder")
    if holder is None:  # pragma: no cover - middleware not installed
        raise RuntimeError("DBSessionMiddleware is not installed")
    if "session" not in holder:
        holder["session"] = get_sessionmaker()()
    return holder["session"]


@contextmanager
def session_scope() -> Iterator[Session]:
    """Session for scripts and workers: commits on success, rolls back on error."""
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
