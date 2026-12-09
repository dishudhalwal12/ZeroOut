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

        po_cols = {c["name"] for c in inspector.get_columns("purchase_orders")}
        assert {"recommendation_id", "estimated_cost"} <= po_cols
        med_cols = {c["name"] for c in inspector.get_columns("medicines")}
        assert {"default_shelf_life_days"} <= med_cols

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


def test_concurrent_transfer_approve_exactly_one_succeeds():
    """Two concurrent approves on one transfer: exactly one succeeds.

    Exercises the deterministic Transfer row lock (SELECT ... FOR UPDATE)
    on real PostgreSQL: the loser blocks, then sees status != proposed
    and is refused. Gated by TEST_DATABASE_URL like the rest of this file.
    """
    import threading
    from datetime import date, timedelta, timezone

    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker

    from app.services.transfer_service import approve_transfer

    engine = create_engine(PG_URL)
    SessionLocal = sessionmaker(bind=engine)
    now = datetime.now(timezone.utc)
    today = date.today()
    ids: dict[str, int] = {}
    try:
        with engine.begin() as conn:
            ids["src"] = conn.execute(
                text(
                    "INSERT INTO facilities (facility_name, facility_code, facility_type, address,"
                    " latitude, longitude, minimum_storage_capacity, is_active, created_at)"
                    " VALUES ('PG Src', 'PG-SRC', 'Depot', 'x', 1.0, 1.0, 1000, true, :c) RETURNING id"
                ),
                {"c": now},
            ).scalar()
            ids["dst"] = conn.execute(
                text(
                    "INSERT INTO facilities (facility_name, facility_code, facility_type, address,"
                    " latitude, longitude, minimum_storage_capacity, is_active, created_at)"
                    " VALUES ('PG Dst', 'PG-DST', 'Clinic', 'x', 1.1, 1.1, 1000, true, :c) RETURNING id"
                ),
                {"c": now},
            ).scalar()
            ids["med"] = conn.execute(
                text(
                    "INSERT INTO medicines (medicine_name, generic_name, medicine_code, category, unit,"
                    " criticality, minimum_safety_stock, unit_price, storage_requirements, is_active,"
                    " default_shelf_life_days) VALUES ('PG Med', 'PG Generic', 'PG-MED-1', 'Test', 'unit',"
                    " 'Essential', 5, 1.0, 'Room Temperature (15-25C)', true, 365) RETURNING id"
                )
            ).scalar()
            ids["user"] = conn.execute(
                text(
                    "INSERT INTO users (full_name, email, password_hash, role, facility_id, is_active,"
                    " must_change_password, failed_login_count, locked_until, created_at)"
                    " VALUES ('PG Admin', 'pg-admin@example.invalid', 'x', 'System Administrator', NULL,"
                    " true, false, 0, NULL, :c) RETURNING id"
                ),
                {"c": now},
            ).scalar()
            ids["inv"] = conn.execute(
                text(
                    "INSERT INTO inventory (facility_id, medicine_id, total_quantity, reserved_quantity, updated_at)"
                    " VALUES (:f, :m, 500, 0, :c) RETURNING id"
                ),
                {"f": ids["src"], "m": ids["med"], "c": now},
            ).scalar()
            ids["batch"] = conn.execute(
                text(
                    "INSERT INTO medicine_batches (inventory_id, batch_number, quantity, manufacturing_date,"
                    " expiry_date, storage_requirements, created_at)"
                    " VALUES (:i, 'PG-B01', 400, :today, :exp, 'Room Temperature (15-25C)', :c) RETURNING id"
                ),
                {"i": ids["inv"], "today": today, "exp": today + timedelta(days=180), "c": now},
            ).scalar()
            ids["transfer"] = conn.execute(
                text(
                    "INSERT INTO transfers (source_facility_id, destination_facility_id, medicine_id, batch_id,"
                    " quantity, transportation_time_days, status, proposed_by, approved_by, approved_at, created_at)"
                    " VALUES (:s, :d, :m, :b, 10, 1.0, 'proposed', :u, NULL, NULL, :c) RETURNING id"
                ),
                {"s": ids["src"], "d": ids["dst"], "m": ids["med"], "b": ids["batch"], "u": ids["user"], "c": now},
            ).scalar()

        barrier = threading.Barrier(2)
        outcomes: dict[int, str] = {}

        def attempt(slot: int) -> None:
            db = SessionLocal()
            try:
                barrier.wait(timeout=10)
                approve_transfer(db, ids["transfer"], ids["user"])
                outcomes[slot] = "ok"
            except HTTPException:
                outcomes[slot] = "refused"
            except Exception as exc:  # pragma: no cover - diagnostic path
                outcomes[slot] = f"error:{type(exc).__name__}"
            finally:
                db.close()

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert sorted(outcomes.values()) == ["ok", "refused"], outcomes
    finally:
        with engine.begin() as conn:
            for statement, params in [
                ("DELETE FROM transfers WHERE id = :v", {"v": ids.get("transfer")}),
                ("DELETE FROM medicine_batches WHERE id = :v", {"v": ids.get("batch")}),
                ("DELETE FROM inventory WHERE id = :v", {"v": ids.get("inv")}),
                ("DELETE FROM users WHERE id = :v", {"v": ids.get("user")}),
                ("DELETE FROM medicines WHERE id = :v", {"v": ids.get("med")}),
                ("DELETE FROM facilities WHERE id = :v", {"v": ids.get("src")}),
                ("DELETE FROM facilities WHERE id = :v", {"v": ids.get("dst")}),
            ]:
                if params["v"] is not None:
                    conn.execute(text(statement), params)
        engine.dispose()
