"""Focused coverage-lift tests for main/predictions/worker/assistant/transfer paths."""

import asyncio
import threading
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text

from app import main as main_mod
from app.core.config import get_settings
from app.database.session import get_db
from app.main import app, lifespan
from app.models import Inventory, Medicine, MedicineBatch, Transfer, User
from app.services.prediction_worker import PredictionBackgroundWorker

TODAY = date.today()
PASSWORD = "TestDemoPassword!26"


def _login(client, email):
    resp = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD},
        headers={"X-Token-Response": "bearer"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _session(client):
    factory = client.app.dependency_overrides[get_db]
    return next(factory())


# --- app/main.py: schema reconcile -------------------------------------------------


def test_reconcile_vercel_schema_adds_missing_columns_and_stamps(tmp_path, monkeypatch):
    import alembic.command

    eng = create_engine(f"sqlite:///{tmp_path}/partial.db")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
    monkeypatch.setattr(main_mod, "engine", eng)
    stamps = []
    monkeypatch.setattr(alembic.command, "stamp", lambda cfg, rev: stamps.append(rev))
    main_mod._reconcile_vercel_schema()
    cols = {c["name"] for c in inspect(eng).get_columns("users")}
    assert {"email", "is_active", "failed_login_count"} <= cols
    assert stamps == ["head"]
    eng.dispose()


def test_reconcile_vercel_schema_stamp_failure_is_logged_not_raised(tmp_path, monkeypatch):
    import alembic.command

    eng = create_engine(f"sqlite:///{tmp_path}/empty.db")
    monkeypatch.setattr(main_mod, "engine", eng)

    def _boom(cfg, rev):
        raise RuntimeError("stamp boom")

    monkeypatch.setattr(alembic.command, "stamp", _boom)
    main_mod._reconcile_vercel_schema()  # swallowed + logged
    eng.dispose()


# --- app/main.py: lifespan branches -------------------------------------------------


def _fake_lifespan_db(counts):
    db = MagicMock()
    db.query.return_value.count.side_effect = counts
    return db


def _run_lifespan():
    async def _run():
        async with lifespan(app):
            pass

    asyncio.run(_run())


def test_lifespan_reraises_runtime_error(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: _fake_lifespan_db([1]))
    monkeypatch.setattr(main_mod, "initialize_database", MagicMock(side_effect=RuntimeError("boot fail")))
    monkeypatch.setattr(main_mod.prediction_worker, "shutdown", lambda timeout=2.0: None)
    with pytest.raises(RuntimeError, match="boot fail"):
        _run_lifespan()


def test_lifespan_swallows_generic_error_outside_production(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(main_mod.settings, "ENVIRONMENT", "development")
    fake_db = _fake_lifespan_db([1])
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: fake_db)
    monkeypatch.setattr(main_mod, "initialize_database", MagicMock(side_effect=ValueError("boom")))
    monkeypatch.setattr(main_mod.prediction_worker, "shutdown", lambda timeout=2.0: None)
    _run_lifespan()  # logged, not raised


def test_lifespan_reraises_generic_error_in_production(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(main_mod.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: _fake_lifespan_db([1]))
    monkeypatch.setattr(main_mod, "initialize_database", MagicMock(side_effect=ValueError("prod boom")))
    monkeypatch.setattr(main_mod.prediction_worker, "shutdown", lambda timeout=2.0: None)
    with pytest.raises(ValueError, match="prod boom"):
        _run_lifespan()


def test_lifespan_vercel_inline_warmup_failure_is_logged(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: _fake_lifespan_db([0, 0]))
    monkeypatch.setattr(main_mod, "initialize_database", lambda db, **_kw: {"facilities": 12})
    monkeypatch.setattr(
        main_mod.prediction_worker, "run_inline", MagicMock(side_effect=RuntimeError("warmup boom"))
    )
    _run_lifespan()


def test_lifespan_vercel_skips_inline_when_not_seeded_now(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: _fake_lifespan_db([3, 0]))
    monkeypatch.setattr(main_mod, "initialize_database", lambda db, **_kw: {"facilities": 12})
    inline = MagicMock()
    monkeypatch.setattr(main_mod.prediction_worker, "run_inline", inline)
    _run_lifespan()
    inline.assert_not_called()


def test_lifespan_non_vercel_triggers_worker(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(main_mod.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: _fake_lifespan_db([0, 0]))
    monkeypatch.setattr(main_mod, "initialize_database", lambda db, **_kw: {"facilities": 12})
    triggered = []
    monkeypatch.setattr(main_mod.prediction_worker, "trigger", lambda *a, **kw: triggered.append(True) or True)
    monkeypatch.setattr(main_mod.prediction_worker, "shutdown", lambda timeout=2.0: None)
    _run_lifespan()
    assert triggered == [True]


# --- app/main.py: handlers/static ----------------------------------------------------


def test_integrity_error_handler_maps_to_422():
    from sqlalchemy.exc import IntegrityError

    err = IntegrityError("INSERT", {}, Exception("fk"))
    resp = asyncio.run(main_mod.integrity_error_handler(MagicMock(), err))
    assert resp.status_code == 422
    resp2 = asyncio.run(main_mod.integrity_error_handler(MagicMock(), object()))
    assert resp2.status_code == 422


def test_health_check_failure_returns_503():
    db = MagicMock()
    db.execute.side_effect = RuntimeError("db down")
    resp = main_mod.health_check(db=db)
    assert resp.status_code == 503


def test_static_and_spa_handlers(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>spa</html>")
    (tmp_path / "favicon.ico").write_bytes(b"icon")
    (tmp_path / "robots.txt").write_text("ua")
    monkeypatch.setattr(main_mod, "FRONTEND_DIST", tmp_path)
    monkeypatch.setattr(main_mod, "_HAS_FRONTEND", True)
    assert asyncio.run(main_mod.favicon()).status_code == 200
    assert asyncio.run(main_mod.serve_root()).status_code == 200
    assert asyncio.run(main_mod.serve_spa(MagicMock(), "robots.txt")).status_code == 200
    assert asyncio.run(main_mod.serve_spa(MagicMock(), "some/route")).status_code == 200
    monkeypatch.setattr(main_mod, "_HAS_FRONTEND", False)
    assert asyncio.run(main_mod.serve_spa(MagicMock(), "some/route")).status_code == 404


# --- app/api/predictions.py helpers + error paths ------------------------------------


def test_parse_feature_importances_branches():
    from app.api.predictions import _parse_feature_importances

    assert _parse_feature_importances(None) == {}
    assert _parse_feature_importances("") == {}
    assert _parse_feature_importances("not-json") == {}
    assert _parse_feature_importances("[1,2]") == {}
    assert _parse_feature_importances('{"a": 1, "b": "x", "c": 2.5}') == {"a": 1.0, "c": 2.5}


def test_persist_job_outcome_branches(monkeypatch):
    from app.api import predictions as pred_api

    row = MagicMock()
    db = MagicMock()
    db.get.return_value = row
    monkeypatch.setattr(pred_api, "SessionLocal", lambda: db)
    pred_api._persist_job_outcome(7, "completed", 3, None)
    assert row.status == "completed" and row.predictions_count == 3
    db.get.return_value = None
    pred_api._persist_job_outcome(999, "failed", None, "err")  # missing row: silent return
    db.close.assert_called()


def test_prediction_status_invalid_and_missing_job(client):
    headers = _login(client, "network@zeroout.ai")
    assert client.get("/api/predictions/status?job_id=abc", headers=headers).status_code == 404
    assert client.get("/api/predictions/status?job_id=999999", headers=headers).status_code == 404


def test_predictions_run_inline_failure_returns_500(client, monkeypatch):
    from app.api import predictions as pred_api

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(pred_api, "run_predictions", MagicMock(side_effect=RuntimeError("ml boom")))
    headers = _login(client, "network@zeroout.ai")
    resp = client.post("/api/predictions/run", headers=headers, json={"facility_id": 1})
    assert resp.status_code == 500, resp.text


def test_predictions_run_captures_runner_and_callbacks(client, monkeypatch):
    from app.api import predictions as pred_api

    monkeypatch.delenv("VERCEL", raising=False)
    captured = {}

    def fake_submit(**kwargs):
        captured.update(kwargs)
        return "job-x"

    monkeypatch.setattr(pred_api.prediction_worker, "submit", fake_submit)
    monkeypatch.setattr(pred_api, "run_predictions", lambda db, **_kw: [])
    headers = _login(client, "network@zeroout.ai")
    resp = client.post("/api/predictions/run", headers=headers, json={})
    assert resp.status_code == 202, resp.text
    session = MagicMock()
    session.get.return_value = MagicMock()
    assert captured["runner"](session) == []
    captured["on_complete"](0)
    captured["on_failure"]("boom")


# --- prediction_worker branches -------------------------------------------------------


def test_worker_list_jobs_and_record_guards():
    worker = PredictionBackgroundWorker()
    job = worker.run_inline(runner=lambda _db: [1], session_factory=lambda: MagicMock())
    assert [j["job_id"] for j in worker.list_jobs()] == [job["job_id"]]
    worker._record_job(None, status="completed")
    worker._record_job("missing", status="completed")
    worker._record_job(job["job_id"], status=123, last_count="x", attempts=True, last_error=123)
    kept = worker.get_job(job["job_id"])
    assert kept["status"] == "completed" and kept["last_count"] == 1
    worker._record_job(job["job_id"], status="failed", last_count=9, attempts=4, last_error=None)
    updated = worker.get_job(job["job_id"])
    assert updated["last_count"] == 9 and updated["attempts"] == 4


def test_worker_wait_shutdown_and_eviction():
    worker = PredictionBackgroundWorker()
    assert worker.wait(timeout=0.1) is True
    worker.shutdown(timeout=0.1)
    assert worker._stop_event.is_set()
    filler = PredictionBackgroundWorker()
    for i in range(140):
        filler._jobs[f"job-{i}"] = {
            "job_id": f"job-{i}", "status": "completed", "last_count": 0,
            "attempts": 1, "last_error": None, "facility_id": None, "medicine_id": None,
        }
    filler._current_job_id = "job-139"
    filler._evict_jobs_locked()
    assert len(filler._jobs) <= 128 and "job-139" in filler._jobs


def test_worker_notify_callback_failures_are_swallowed():
    from app.services.prediction_job_types import _JobSpec

    def _boom(*_a):
        raise RuntimeError("callback boom")

    spec = _JobSpec(
        job_id="j1", runner=lambda _db: [], session_factory=MagicMock, max_retries=0,
        retry_delay_seconds=0.0, force=True, on_complete=_boom, on_failure=_boom,
    )
    PredictionBackgroundWorker._notify_complete(spec, 1)
    PredictionBackgroundWorker._notify_failure(spec)
    quiet = _JobSpec(
        job_id="j2", runner=lambda _db: [], session_factory=MagicMock, max_retries=0,
        retry_delay_seconds=0.0, force=True,
    )
    PredictionBackgroundWorker._notify_complete(quiet, 1)
    PredictionBackgroundWorker._notify_failure(quiet)


def test_worker_queued_job_runs_after_current():
    worker = PredictionBackgroundWorker()
    gate = threading.Event()
    calls = []

    def slow(_db):
        gate.wait(timeout=3.0)
        calls.append("slow")
        return [1]

    def fast(_db):
        calls.append("fast")
        return [2, 3]

    id1 = worker.submit(runner=slow, session_factory=lambda: MagicMock(), facility_id=1)
    id2 = worker.submit(runner=fast, session_factory=lambda: MagicMock(), facility_id=2)
    assert id1 and id2 and id1 != id2
    assert worker.get_job(id2)["status"] == "queued"
    gate.set()
    assert worker.wait(timeout=5.0) is True
    assert calls == ["slow", "fast"]
    assert worker.get_job(id2)["status"] == "completed"
    assert worker.get_job(id2)["last_count"] == 2


def test_worker_stopped_during_retry_sleep():
    worker = PredictionBackgroundWorker()

    def always_fail(_db):
        raise RuntimeError("down")

    worker.trigger(
        session_factory=lambda: MagicMock(), runner=always_fail,
        max_retries=10, retry_delay_seconds=30.0,
    )
    worker._stop_event.wait(timeout=0.5)
    worker.shutdown(timeout=3.0)
    assert worker.get_status()["status"] == "stopped"
    assert worker.get_status()["last_error"] == "Prediction warmup failed; see server logs"


# --- assistant engine branches ----------------------------------------------------------


def _shortage(facility_name, medicine_name):
    from app.schemas.assistant import CriticalShortageInfo

    return CriticalShortageInfo(
        facility=1, facility_name=facility_name, medicine_name=medicine_name,
        daily_demand=2.0, risk_level="Critical", contributing_factors="low stock",
        recommended_action="redistribute",
    )


def test_assistant_filter_shortages_branches():
    from app.schemas.assistant import AssistantContext
    from app.services.assistant.engine import _filter_shortages
    from app.services.assistant.entities import AssistantEntities

    ctx = AssistantContext(critical_shortages=[
        _shortage("Facility A", "Medicine X"), _shortage("Facility B", "Medicine Y"),
    ])
    assert len(_filter_shortages(ctx, AssistantEntities(medicine_name="Medicine X"))) == 1
    assert len(_filter_shortages(ctx, AssistantEntities(medicine_name="Nope"))) == 2
    assert len(_filter_shortages(ctx, AssistantEntities(facility_name="Facility B"))) == 1
    assert len(_filter_shortages(ctx, AssistantEntities(facility_name="Nope"))) == 2


def test_assistant_expiry_answer_entity_filtering_and_typed_numbers():
    from app.schemas.assistant import AssistantContext, ExpiringBatchInfo
    from app.services.assistant.engine import _deterministic_answer
    from app.services.assistant.entities import AssistantEntities
    from app.services.assistant.grounding import _collect_typed_numbers
    from app.services.assistant.intent import Intent

    ctx = AssistantContext(expiring_batches=[
        ExpiringBatchInfo(batch_number="B1", facility_name="Facility A", medicine_name="Medicine X",
                          quantity=10, days_remaining=5, quantity_at_risk=4),
        ExpiringBatchInfo(batch_number="B2", facility_name="Facility B", medicine_name="Medicine Y",
                          quantity=10, days_remaining=5, quantity_at_risk=4),
    ])
    ans = _deterministic_answer(
        "expiry?", ctx, intent=Intent.EXPIRY,
        entities=AssistantEntities(medicine_name="Medicine X", facility_name="Facility A"),
    )
    assert "Medicine X" in ans and "Medicine Y" not in ans
    allowed = []
    _collect_typed_numbers(True, "daily_demand", allowed)
    _collect_typed_numbers({"daily_demand": 5, "label": 99}, None, allowed)
    _collect_typed_numbers(["x", 2], "quantity", allowed)
    assert allowed == [5.0, 2.0]


def test_gemini_http_and_malformed_fallbacks(monkeypatch):
    import httpx

    from app.schemas.assistant import AssistantContext
    from app.services.assistant import engine as eng
    from app.services.assistant.entities import AssistantEntities  # noqa: F401

    monkeypatch.setattr(eng, "_gather_context", lambda db, facility_id=None: AssistantContext())
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", "test-gemini-key")

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {}  # malformed: candidates missing -> KeyError path

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **kw):
            return FakeResp()

    monkeypatch.setattr(eng.httpx, "Client", FakeClient)
    out = eng.answer_assistant_query(MagicMock(), "What is the network status?")
    assert out["provider"] == "Deterministic Supply-Chain Engine"

    class FailClient(FakeClient):
        def post(self, *a, **kw):
            raise httpx.ConnectError("down", request=httpx.Request("POST", "https://x.test"))

    monkeypatch.setattr(eng.httpx, "Client", FailClient)
    out2 = eng.answer_assistant_query(MagicMock(), "What is the network status?")
    assert out2["provider"] == "Deterministic Supply-Chain Engine"


# --- transfer_service guard branches (real seeded DB, module-scoped) --------------------


def _batch(db, inventory_id, number, quantity, expiry_days, storage="Room Temperature (15-25C)"):
    batch = MedicineBatch(
        inventory_id=inventory_id, batch_number=number, quantity=quantity,
        manufacturing_date=TODAY - timedelta(days=30),
        expiry_date=TODAY + timedelta(days=expiry_days), storage_requirements=storage,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


def _inventory(db, facility_id, medicine_id, total):
    inv = Inventory(facility_id=facility_id, medicine_id=medicine_id, total_quantity=total, reserved_quantity=0)
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


def _fresh_pair(db, room_only=False):
    """Find an unseeded (facility, medicine) pair so guard fixtures never
    collide with the seeded inventory unique constraint."""
    from app.models import Facility

    fac_ids = [r[0] for r in db.query(Facility.id).order_by(Facility.id.asc()).all()]
    for med in db.query(Medicine).order_by(Medicine.id.asc()).all():
        if room_only and not med.storage_requirements.startswith("Room Temperature"):
            continue
        for fac_id in fac_ids:
            exists = db.query(Inventory).filter(
                Inventory.facility_id == fac_id, Inventory.medicine_id == med.id
            ).first()
            if exists is None:
                return fac_id, med
    raise AssertionError("no fresh inventory pair available")


def _other_fac(db, fac_id):
    from app.models import Facility

    return next(r[0] for r in db.query(Facility.id).all() if r[0] != fac_id)


def test_transfer_create_quantity_and_expired_batch_guards(client):
    from app.services.transfer_service import create_transfer_proposal

    db = _session(client)
    try:
        with pytest.raises(HTTPException) as ei:
            create_transfer_proposal(db, 1, 2, 1, 1, 0, 1.0, 1)
        assert ei.value.status_code == 400
        fac_id, med = _fresh_pair(db)
        inv = _inventory(db, fac_id, med.id, 50)
        expired = _batch(db, inv.id, "COV-EXP-1", 10, -1)
        with pytest.raises(HTTPException) as ei2:
            create_transfer_proposal(db, fac_id, _other_fac(db, fac_id), med.id, expired.id, 1, 1.0, 1)
        assert ei2.value.status_code == 400
        # Medicine missing (orphan inventory, FKs off in SQLite fixtures)
        orphan_inv = _inventory(db, 1, 9999, 50)
        orphan_batch = _batch(db, orphan_inv.id, "COV-ORPH-1", 10, 100)
        with pytest.raises(HTTPException) as ei3:
            create_transfer_proposal(db, 1, 2, 9999, orphan_batch.id, 1, 1.0, 1)
        assert ei3.value.status_code == 404
    finally:
        db.rollback()
        db.close()


def test_transfer_approve_guards(client):
    from app.services.transfer_service import approve_transfer

    db = _session(client)
    try:
        missing = Transfer(source_facility_id=2, destination_facility_id=1, medicine_id=1,
                           batch_id=999999, quantity=1, transportation_time_days=1.0,
                           status="proposed", proposed_by=1)
        db.add(missing)
        db.commit()
        db.refresh(missing)
        with pytest.raises(HTTPException) as ei:
            approve_transfer(db, missing.id, 1)
        assert ei.value.status_code == 400

        fac_id, med = _fresh_pair(db, room_only=True)
        inv = _inventory(db, fac_id, med.id, 100)
        batch = _batch(db, inv.id, "COV-APPR-1", 5, 100)
        over = Transfer(source_facility_id=fac_id, destination_facility_id=_other_fac(db, fac_id), medicine_id=med.id,
                        batch_id=batch.id, quantity=50, transportation_time_days=1.0,
                        status="proposed", proposed_by=1)
        med_missing = Transfer(
            source_facility_id=fac_id, destination_facility_id=_other_fac(db, fac_id), medicine_id=9999,
                               batch_id=batch.id, quantity=1, transportation_time_days=1.0,
                               status="proposed", proposed_by=1)
        db.add_all([over, med_missing])
        db.commit()
        with pytest.raises(HTTPException) as ei2:
            approve_transfer(db, over.id, 1)
        assert ei2.value.status_code == 400
        with pytest.raises(HTTPException) as ei3:
            approve_transfer(db, med_missing.id, 1)
        assert ei3.value.status_code == 404
    finally:
        db.rollback()
        db.close()


def test_transfer_approve_safety_stock_guard(client):
    from app.services.transfer_service import approve_transfer

    db = _session(client)
    try:
        fac_id, med = _fresh_pair(db, room_only=True)
        total = med.minimum_safety_stock + 20
        inv = _inventory(db, fac_id, med.id, total)
        batch = _batch(db, inv.id, "COV-SAFE-1", total, 200)
        tr = Transfer(source_facility_id=fac_id, destination_facility_id=_other_fac(db, fac_id), medicine_id=med.id,
                      batch_id=batch.id, quantity=30, transportation_time_days=1.0,
                      status="proposed", proposed_by=1)
        db.add(tr)
        db.commit()
        db.refresh(tr)
        with pytest.raises(HTTPException) as ei:
            approve_transfer(db, tr.id, 1)
        assert ei.value.status_code == 400  # 100 - 95 = 5 < safety stock 10
    finally:
        db.rollback()
        db.close()


def test_transfer_reject_approved_releases_reservation(client):
    from app.services.transfer_service import approve_transfer, create_transfer_proposal, reject_transfer

    db = _session(client)
    try:
        src = db.query(Inventory).filter(Inventory.facility_id == 2, Inventory.medicine_id == 1).first()
        batch = (
            db.query(MedicineBatch)
            .filter(MedicineBatch.inventory_id == src.id)
            .order_by(MedicineBatch.expiry_date.asc())
            .first()
        )
        tr = create_transfer_proposal(db, 2, 1, 1, batch.id, 5, 1.0, 1)
        approve_transfer(db, tr.id, 1)
        db.refresh(src)
        reserved_after_approve = src.reserved_quantity
        reject_transfer(db, tr.id, 1)
        db.refresh(src)
        db.refresh(tr)
        assert tr.status == "rejected"
        assert src.reserved_quantity == reserved_after_approve - 5
    finally:
        db.rollback()
        db.close()


def test_transfer_dispatch_and_receive_guards(client):
    from app.services.transfer_service import dispatch_transfer, receive_transfer

    db = _session(client)
    try:
        manager = db.query(User).filter(User.email == "manager.a@zeroout.ai").first()
        missing_batch = Transfer(source_facility_id=2, destination_facility_id=1, medicine_id=1,
                                 batch_id=999999, quantity=1, transportation_time_days=1.0,
                                 status="approved", proposed_by=1)
        proposed = Transfer(source_facility_id=2, destination_facility_id=1, medicine_id=1,
                            batch_id=1, quantity=1, transportation_time_days=1.0,
                            status="proposed", proposed_by=1)
        db.add_all([missing_batch, proposed])
        db.commit()
        db.refresh(missing_batch)
        db.refresh(proposed)
        with pytest.raises(HTTPException) as ei:
            dispatch_transfer(db, missing_batch.id, 1)  # peek missing -> 400
        assert ei.value.status_code == 400
        with pytest.raises(HTTPException) as ei2:
            dispatch_transfer(db, proposed.id, 1, actor=manager)  # foreign facility -> 403
        assert ei2.value.status_code == 403
        # Insufficient total inventory on dispatch
        fac_id, med = _fresh_pair(db, room_only=True)
        inv = _inventory(db, fac_id, med.id, 2)
        batch = _batch(db, inv.id, "COV-DISP-1", 50, 200)
        approved = Transfer(
            source_facility_id=fac_id, destination_facility_id=_other_fac(db, fac_id), medicine_id=med.id,
                            batch_id=batch.id, quantity=10, transportation_time_days=1.0,
                            status="approved", proposed_by=1)
        db.add(approved)
        db.commit()
        db.refresh(approved)
        with pytest.raises(HTTPException) as ei3:
            dispatch_transfer(db, approved.id, 1)
        assert ei3.value.status_code == 400
        with pytest.raises(HTTPException) as ei4:
            receive_transfer(db, approved.id, 1, actor=manager)  # not in_transit -> 400 (actor passes: dest=1)
        assert ei4.value.status_code == 400
        with pytest.raises(HTTPException) as ei5:
            receive_transfer(db, 999999, 1)
        assert ei5.value.status_code == 404
    finally:
        db.rollback()
        db.close()


def test_transfer_receive_merges_matching_dest_batch(client):
    from app.services.transfer_service import receive_transfer

    db = _session(client)
    try:
        src_fac, med = _fresh_pair(db, room_only=True)
        src_inv = _inventory(db, src_fac, med.id, 100)
        src_batch = _batch(db, src_inv.id, "COV-MERGE-1", 40, 150)
        dest_fac = next(
            f for f in range(1, 13)
            if f != src_fac and db.query(Inventory).filter(
                Inventory.facility_id == f, Inventory.medicine_id == med.id).first() is None
        )
        dest_inv = _inventory(db, dest_fac, med.id, 10)
        dest_batch = MedicineBatch(
            inventory_id=dest_inv.id, batch_number="COV-MERGE-1", quantity=3,
            manufacturing_date=TODAY - timedelta(days=20), expiry_date=src_batch.expiry_date,
            storage_requirements="Room Temperature (15-25C)",
        )
        tr = Transfer(source_facility_id=src_fac, destination_facility_id=dest_fac, medicine_id=med.id,
                      batch_id=src_batch.id, quantity=5, transportation_time_days=1.0,
                      status="in_transit", proposed_by=1)
        db.add_all([dest_batch, tr])
        db.commit()
        db.refresh(dest_batch)
        db.refresh(tr)
        receive_transfer(db, tr.id, 1)
        db.refresh(dest_batch)
        assert dest_batch.quantity == 8
    finally:
        db.rollback()
        db.close()


# --- storage matrix + MOQ + reports bounds ----------------------------------------------


def test_can_store_matrix():
    from app.algorithms.optimization import can_store

    assert can_store("Cold Chain (2-8C)", "Cold Chain (2-8C)")
    assert can_store("Refrigerated (2-8C)", "Cold Chain (2-8C)")
    assert not can_store("Cold Chain (2-8C)", "Room Temperature (15-25C)")
    assert can_store("Protected from Light (15-25C)", "Controlled (15-25C)")
    assert can_store("Protected from Light (15-25C)", "Cold Chain (2-8C)")
    assert can_store("Protected from Light (15-25C)", "Protected from Light (15-25C)")
    assert not can_store("Protected from Light (15-25C)", "Room Temperature (15-25C)")
    assert can_store("Room Temperature (15-25C)", "Regional Depot")
    assert can_store("Custom Thing", "Custom Thing")
    assert not can_store("Custom Thing", "Other Thing")


def test_can_store_allows_room_temp_donor_to_cold_receiver():
    from tests.test_algorithm_edge_cases import _donor, _receiver

    plans = None
    from app.algorithms.optimization import optimize_redistribution

    donor = _donor(storage_requirements="Room Temperature (15-25C)")
    receiver = _receiver(storage_requirements="Cold Chain (2-8C)")
    plans = optimize_redistribution([donor], [receiver], TODAY)
    assert len(plans) == 1


def test_calculate_procurement_moq_and_pack_sizing():
    from app.algorithms.procurement import calculate_procurement

    base = dict(
        usable_stock=0, daily_demand=2.0, safety_stock=0, lead_time_days=5,
        planning_period_days=10, confirmed_incoming_qty=0,
        planned_redistribution_in_qty=0, unit_price=10.0, ref_date=TODAY,
    )
    raw = calculate_procurement(**base)
    assert raw.recommended_quantity == 20
    packed = calculate_procurement(**base, pack_size=12)
    assert packed.recommended_quantity == 24
    moq = calculate_procurement(**base, min_order_quantity=50, pack_size=12)
    assert moq.recommended_quantity == 60
    assert moq.estimated_cost == 600.0
    floor_only = calculate_procurement(**base, min_order_quantity=50)
    assert floor_only.recommended_quantity == 50
    none_needed = calculate_procurement(**{**base, "usable_stock": 999}, min_order_quantity=50, pack_size=12)
    assert none_needed.recommended_quantity == 0


def test_reports_export_limit_bounds_rows(client, monkeypatch):
    headers = _login(client, "network@zeroout.ai")
    monkeypatch.setenv("VERCEL", "1")
    assert client.post("/api/predictions/run", headers=headers, json={}).status_code == 200
    resp = client.get("/api/reports/export?limit=1", headers=headers)
    assert resp.status_code == 200, resp.text
    lines = [ln for ln in resp.text.splitlines() if ln.strip()]
    assert len(lines) == 2  # header + exactly 1 bounded row
    summary = client.get("/api/reports/summary?limit=1", headers=headers)
    assert summary.status_code == 200, summary.text
    alerts = client.get("/api/alerts?limit=1", headers=headers)
    assert alerts.status_code == 200 and len(alerts.json()) <= 1
