"""
Database engine and session management.

Supports both deployment targets from one code path:

* **SQLite** (default) — zero-infrastructure local development. Uses
  ``StaticPool``-free default pooling with ``check_same_thread=False`` and
  enables WAL journalling plus foreign-key enforcement, which SQLite leaves
  *off* by default (so ``ON DELETE CASCADE`` would silently not fire).
* **PostgreSQL** — the structured-analytics store. Uses a pre-ping'd
  ``QueuePool`` sized from configuration so connections dropped by a proxy are
  recycled instead of surfacing as ``OperationalError`` mid-request.
"""

from __future__ import annotations

import logging
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from core.config import settings

logger = logging.getLogger(__name__)

DATABASE_URL = settings.resolved_database_url()


def _build_engine() -> Engine:
    if settings.is_sqlite:
        settings.SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
        return create_engine(
            DATABASE_URL,
            echo=settings.DB_ECHO,
            future=True,
            # FastAPI serves requests across a thread pool; SQLite objects are
            # otherwise pinned to their creating thread.
            connect_args={"check_same_thread": False},
        )
    return create_engine(
        DATABASE_URL,
        echo=settings.DB_ECHO,
        future=True,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_recycle=1800,
    )


engine = _build_engine()


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, _connection_record) -> None:
    """Turn on the SQLite pragmas the schema actually depends on."""
    if not settings.is_sqlite:
        return
    cursor = dbapi_connection.cursor()
    try:
        # Without this, every ON DELETE CASCADE in the model is a no-op.
        cursor.execute("PRAGMA foreign_keys=ON")
        # WAL lets readers proceed during writes — needed because exam sessions
        # write on every answered question while dashboards read concurrently.
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=engine, future=True, expire_on_commit=False
)

Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped session.

    Rolls back on an unhandled exception so a failed request can never leave a
    partially-applied transaction for the next caller on this connection.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def describe_database() -> dict:
    """Connection summary for the admin system-health panel (no credentials)."""
    url = engine.url
    return {
        "dialect": url.get_backend_name(),
        "driver": url.get_driver_name(),
        "database": url.database,
        "host": url.host,
        "port": url.port,
        "isSqlite": settings.is_sqlite,
        "poolSize": None if settings.is_sqlite else settings.DB_POOL_SIZE,
    }
