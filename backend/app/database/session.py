"""
SQLAlchemy engine and session factory.

SQLite connections enable foreign_keys + WAL via a connect event;
on Vercel (VERCEL=1) NullPool + pool_pre_ping avoid handing a frozen
serverless instance a stale pooled socket. get_db is the FastAPI
dependency every router uses.
"""

import os
from collections.abc import Generator
from typing import Protocol

from sqlalchemy import create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class _PoolConnectionRecord(Protocol):
    """SQLAlchemy pool connection-record object passed to connect events."""


settings = get_settings()
db_url = settings.normalized_database_url

connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}

# Serverless (Vercel Python Functions freeze/thaw between invocations): a
# pooled connection can be handed back long after its socket went stale.
# NullPool opens a fresh connection per session and
# pool_pre_ping=True additionally validates it before use, so Neon /
# Supabase serverless Postgres never fails on a dead socket. Local /
# Render / Docker keep SQLAlchemy's default QueuePool untouched.
engine_kwargs: dict[str, type[NullPool]] = {}
if os.getenv("VERCEL") == "1":
    engine_kwargs["poolclass"] = NullPool

engine = create_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    **engine_kwargs,
)

if db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: DBAPIConnection, _connection_record: _PoolConnectionRecord) -> None:
        """Per-connection SQLite pragmas: foreign_keys ON, WAL journal, synchronous NORMAL."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped session and always close it (FastAPI dependency)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
