"""PostgreSQL integration proof (runs in CI against postgres:16-alpine).

Skipped unless TEST_DATABASE_URL is set. The CI postgres job runs
``alembic upgrade head`` against a real PostgreSQL database first, then
this module verifies the migrated schema (including the Phase 1/2 columns
and token tables) and transactional behaviour with rollback.
"""

import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text

PG_URL = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not PG_URL, reason="TEST_DATABASE_URL not set (PostgreSQL CI job only)"
)


def test_alembic_head_schema_and_transaction_rollback():
    engine = create_engine(PG_URL)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {"users", "predictions", "refresh_tokens", "revoked_tokens"} <= tables

        user_cols = {c["name"] for c in inspector.get_columns("users")}
        assert {"must_change_password", "failed_login_count", "locked_until"} <= user_cols

        pred_cols = {c["name"] for c in inspector.get_columns("predictions")}
        assert {
            "demand_low",
            "demand_high",
            "dos_low",
            "dos_high",
            "stockout_date_earliest",
            "stockout_date_latest",
            "model_feature_importances",
        } <= pred_cols

        probe_email = "pg-probe-transaction@example.invalid"
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (full_name, email, password_hash, role, facility_id,"
                    " is_active, must_change_password, failed_login_count, locked_until, created_at)"
                    " VALUES (:n, :e, :h, :r, NULL, true, false, 0, NULL, :c)"
                ),
                {
                    "n": "PG Probe",
                    "e": probe_email,
                    "h": "not-a-real-hash",
                    "r": "System Administrator",
                    "c": datetime.now(timezone.utc),
                },
            )
            row = conn.execute(
                text("SELECT id FROM users WHERE email = :e FOR UPDATE"), {"e": probe_email}
            ).first()
            assert row is not None
            conn.rollback()

        with engine.connect() as conn:
            remaining = conn.execute(
                text("SELECT COUNT(*) FROM users WHERE email = :e"), {"e": probe_email}
            ).scalar()
            assert remaining == 0
    finally:
        engine.dispose()
