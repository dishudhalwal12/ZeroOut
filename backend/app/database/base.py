"""Declarative base and shared timestamp helper for all ORM models."""

from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base; every table in ``app.models`` registers here."""

    pass


def utcnow() -> datetime:
    """Timezone-aware current UTC timestamp (column default)."""
    return datetime.now(UTC)
