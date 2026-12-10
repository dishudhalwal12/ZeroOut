"""Additive-only Vercel schema reconciliation.

Vercel functions have no release-phase migration step, and databases
first provisioned via ``create_all`` have no ``alembic_version`` stamp.
After ``create_all`` (new tables), this adds any missing columns to
pre-existing tables (idempotent) and stamps Alembic head so future
schema state is tracked. Alembic remains the canonical migration path
on Render/Docker; this helper never drops or alters existing columns.
"""

import logging
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.database.base import Base

logger = logging.getLogger("zeroout")


def reconcile_vercel_schema(engine_to_reconcile: Engine) -> None:
    """Add missing columns to pre-existing tables and stamp Alembic head.

    ``engine_to_reconcile`` is the SQLAlchemy engine whose database is
    reconciled (passed explicitly so tests can substitute a temp engine).
    Missing-column DDL is additive only; failures while stamping are
    logged and swallowed so a cosmetic stamp never blocks startup.
    """
    inspector = inspect(engine_to_reconcile)
    existing_tables = set(inspector.get_table_names())
    statements: list[str] = []
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing_cols:
                continue
            compiled_type = col.type.compile(dialect=engine_to_reconcile.dialect)
            ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {compiled_type}'
            if not col.nullable and col.default is not None and col.default.is_scalar:
                default: object = getattr(col.default, "arg", None)
                if isinstance(default, bool):
                    is_pg = engine_to_reconcile.dialect.name == "postgresql"
                    literal = ("true" if default else "false") if is_pg else ("1" if default else "0")
                    ddl += f" DEFAULT {literal}"
                elif isinstance(default, (int, float)):
                    ddl += f" DEFAULT {default}"
                elif isinstance(default, str):
                    ddl += " DEFAULT '" + default.replace("'", "''") + "'"
            statements.append(ddl)
    if statements:
        with engine_to_reconcile.begin() as conn:
            for ddl in statements:
                conn.execute(text(ddl))
    if "alembic_version" not in existing_tables:
        try:
            from alembic.config import Config

            from alembic import command

            backend_dir = Path(__file__).resolve().parents[1]
            cfg = Config(str(backend_dir / "alembic.ini"))
            cfg.set_main_option("path_separator", "os")
            cfg.set_main_option("script_location", str(backend_dir / "alembic"))
            command.stamp(cfg, "head")
        except Exception:
            logger.exception("Could not stamp alembic head during Vercel schema reconcile")
