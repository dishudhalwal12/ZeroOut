import asyncio
import threading
import time
from unittest.mock import MagicMock

from app.main import app, lifespan
from app.services.prediction_worker import PredictionBackgroundWorker


def _make_mock_session(prediction_count: int = 0):
    session = MagicMock()
    session.query.return_value.count.return_value = prediction_count
    return session


def test_worker_session_lifecycle_and_idempotency():
    worker = PredictionBackgroundWorker()
    sessions = []

    def session_factory():
        s = _make_mock_session(prediction_count=0)
        sessions.append(s)
        return s

    def fake_runner(_db):
        return [1, 2, 3]

    started = worker.trigger(session_factory=session_factory, runner=fake_runner, retry_delay_seconds=0.01)
    assert started is True
    assert worker.wait(timeout=3.0) is True

    status = worker.get_status()
    assert status["status"] == "completed"
    assert status["last_count"] == 3
    assert status["is_running"] is False
    assert len(sessions) == 1
    sessions[0].close.assert_called_once()

    # If Prediction table already has rows, runner is skipped (idempotent)
    called = []
    started2 = worker.trigger(
        session_factory=lambda: _make_mock_session(prediction_count=10),
        runner=lambda _db: called.append(True) or [],
    )
    assert started2 is True
    assert worker.wait(timeout=3.0) is True
    assert called == []
    assert worker.get_status()["last_count"] == 10


def test_worker_prevents_duplicate_concurrent_jobs():
    worker = PredictionBackgroundWorker()
    gate = threading.Event()
    run_calls = []

    def slow_runner(_db):
        run_calls.append(1)
        gate.wait(timeout=2.0)
        return [1]

    first = worker.trigger(session_factory=lambda: _make_mock_session(0), runner=slow_runner)
    second = worker.trigger(session_factory=lambda: _make_mock_session(0), runner=slow_runner)
    assert first is True
    assert second is False

    gate.set()
    assert worker.wait(timeout=3.0) is True
    assert len(run_calls) == 1


def test_worker_failure_retry_and_terminal_failure_state():
    # Case 1: Fails once, succeeds on retry
    worker = PredictionBackgroundWorker()
    attempts = []

    def flaky_runner(_db):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("Transient DB error")
        return [10, 20]

    worker.trigger(
        session_factory=lambda: _make_mock_session(0),
        runner=flaky_runner,
        max_retries=2,
        retry_delay_seconds=0.01,
    )
    assert worker.wait(timeout=3.0) is True
    st = worker.get_status()
    assert st["status"] == "completed"
    assert st["attempts"] == 2
    assert st["last_error"] is None

    # Case 2: Fails all retries -> status must be 'failed', never 'completed'
    worker_fail = PredictionBackgroundWorker()
    sessions = []

    def sf():
        s = _make_mock_session(0)
        sessions.append(s)
        return s

    def always_fail(_db):
        raise RuntimeError("Persistent DB failure")

    worker_fail.trigger(
        session_factory=sf,
        runner=always_fail,
        max_retries=1,
        retry_delay_seconds=0.01,
    )
    assert worker_fail.wait(timeout=3.0) is True
    st_fail = worker_fail.get_status()
    assert st_fail["status"] == "failed"
    assert st_fail["last_error"] == "Prediction warmup failed; see server logs"
    assert "Persistent DB failure" not in (st_fail["last_error"] or "")
    assert len(sessions) == 2
    for s in sessions:
        s.close.assert_called_once()


def test_lifespan_startup_does_not_block_on_empty_predictions(monkeypatch):
    from app import main as main_mod

    gate = threading.Event()
    triggered = []

    def mock_trigger():
        triggered.append(True)
        return True

    def mock_shutdown(timeout=2.0):
        gate.set()

    monkeypatch.setattr(main_mod.prediction_worker, "trigger", mock_trigger)
    monkeypatch.setattr(main_mod.prediction_worker, "shutdown", mock_shutdown)

    # Ensure Prediction count check returns 0
    fake_db = _make_mock_session(prediction_count=0)
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: fake_db)
    monkeypatch.setattr(main_mod, "initialize_database", lambda db, **_kwargs: {})

    async def run_lifespan():
        t0 = time.perf_counter()
        async with lifespan(app):
            elapsed = time.perf_counter() - t0
            assert elapsed < 2.0
        assert triggered == [True]
        assert gate.is_set()
        fake_db.close.assert_called_once()

    asyncio.run(run_lifespan())


def test_worker_queues_different_scope_and_coalesces_same_scope():
    worker = PredictionBackgroundWorker()
    gate = threading.Event()
    calls: list[str] = []

    def make_session():
        return _make_mock_session(prediction_count=0)

    def runner_a(_db):
        calls.append("a")
        gate.wait(timeout=5.0)
        return [1]

    def runner_b(_db):
        calls.append("b")
        return [2]

    job_a = worker.submit(runner=runner_a, session_factory=make_session, facility_id=1)
    assert job_a
    assert worker.submit(runner=runner_a, session_factory=make_session, facility_id=1) == job_a
    job_b = worker.submit(runner=runner_b, session_factory=make_session, facility_id=2)
    assert job_b and job_b != job_a
    queued_b = worker.get_job(job_b)
    assert queued_b is not None and queued_b["facility_id"] == 2

    gate.set()
    assert worker.wait(timeout=5.0) is True
    assert calls == ["a", "b"]
    assert worker.get_job(job_a)["status"] == "completed"
    assert worker.get_job(job_b)["status"] == "completed"


def test_async_run_returns_202_and_persists_rows(client):
    import time as _time

    login_resp = client.post(
        "/api/auth/login",
        json={"email": "network@zeroout.ai", "password": "TestDemoPassword!26"},
        headers={"X-Token-Response": "bearer"},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    resp = client.post("/api/predictions/run", headers=headers, json={})
    assert resp.status_code == 202, resp.text
    job_id = str(resp.json()["id"])
    assert job_id

    deadline = _time.time() + 300  # full-network refresh may queue behind the startup warmup job
    status = None
    while _time.time() < deadline:
        status_resp = client.get(f"/api/predictions/status?job_id={job_id}", headers=headers)
        assert status_resp.status_code == 200, status_resp.text
        status = status_resp.json()
        if status.get("status") == "completed":
            break
        _time.sleep(0.25)
    assert status is not None and status.get("status") == "completed"
    # The background worker writes through its own SessionLocal (the app DB,
    # not this module's dependency-overridden test DB), so completion is
    # evidenced by the job's persisted row count.
    assert status.get("last_count", 0) > 0


def test_scoped_status_job_from_other_scope_is_forbidden(client):
    import time as _time

    net = client.post(
        "/api/auth/login",
        json={"email": "network@zeroout.ai", "password": "TestDemoPassword!26"},
        headers={"X-Token-Response": "bearer"},
    )
    net_headers = {"Authorization": f"Bearer {net.json()['access_token']}"}
    job_resp = client.post("/api/predictions/run", headers=net_headers, json={})
    assert job_resp.status_code == 202, job_resp.text
    job_id = str(job_resp.json()["id"])

    mgr_resp = client.post(
        "/api/auth/login",
        json={"email": "manager.a@zeroout.ai", "password": "TestDemoPassword!26"},
        headers={"X-Token-Response": "bearer"},
    )
    mgr_headers = {"Authorization": f"Bearer {mgr_resp.json()['access_token']}"}
    scoped = client.get(f"/api/predictions/status?job_id={job_id}", headers=mgr_headers)
    assert scoped.status_code == 403

    deadline = _time.time() + 300  # full-network refresh may queue behind the startup warmup job
    while _time.time() < deadline:
        st = client.get(f"/api/predictions/status?job_id={job_id}", headers=net_headers).json()
        if st.get("status") == "completed":
            break
        _time.sleep(0.25)
