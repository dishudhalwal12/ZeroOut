"""Vercel serverless deployment proofs.

Covers the monorepo entrypoint (``api/index.py`` re-exporting the FastAPI
app), the production-only root requirements, the ``vercel.json`` routing
contract (API/health rewrites to the Python function, SPA fallback,
cache headers, 60s function duration), serverless-safe pooling, and the
``VERCEL=1`` inline prediction path: ``POST /api/predictions/run`` must
complete synchronously without spawning the background worker thread,
while the non-Vercel async path (covered in test_prediction_worker.py)
stays unchanged.
"""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock

from app.main import app as main_app
from app.main import lifespan
from app.services.prediction_worker import PredictionBackgroundWorker

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_api_index():
    spec = importlib.util.spec_from_file_location(
        "zeroout_vercel_api_index", REPO_ROOT / "api" / "index.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_api_index_exports_fastapi_app():
    module = _load_api_index()
    assert module.app is main_app
    paths = main_app.openapi()["paths"]
    assert "/health" in paths
    assert "/api/predictions/run" in paths


def test_vercel_json_routing_and_duration():
    config = json.loads((REPO_ROOT / "vercel.json").read_text())
    assert config["buildCommand"] == "cd frontend && npm ci && npm run build"
    assert config["outputDirectory"] == "frontend/dist"
    assert config["framework"] is None
    assert config["functions"]["api/index.py"]["maxDuration"] == 60

    rewrites = config["rewrites"]
    assert [(r["source"], r["destination"]) for r in rewrites] == [
        ("/api/(.*)", "/api/index.py"),
        ("/health", "/api/index.py"),
        ("/docs", "/api/index.py"),
        ("/redoc", "/api/index.py"),
        ("/openapi.json", "/api/index.py"),
        ("/((?!assets/|favicon\\.svg).*)", "/index.html"),
    ]

    headers = {h["source"]: h["headers"] for h in config["headers"]}
    security = {entry["key"]: entry["value"] for entry in headers["/(.*)"]}
    assert security["Content-Security-Policy"] == (
        "default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    assert security["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
    assert security["X-Frame-Options"] == "DENY"
    assert security["X-Content-Type-Options"] == "nosniff"
    assert security["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert security["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    assets = {entry["key"]: entry["value"] for entry in headers["/assets/(.*)"]}
    assert assets["Cache-Control"] == "public, max-age=31536000, immutable"
    root = {entry["key"]: entry["value"] for entry in headers["/"]}
    assert "no-store" in root["Cache-Control"]
    index = {entry["key"]: entry["value"] for entry in headers["/index.html"]}
    assert index["Cache-Control"] == "no-cache, no-store, must-revalidate"


def test_root_requirements_are_runtime_only():
    lines = [
        line.strip()
        for line in (REPO_ROOT / "requirements.txt").read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    names = {line.split("==")[0].split("[")[0].lower() for line in lines}
    assert {"pytest", "pytest-cov", "ruff", "mypy"}.isdisjoint(names)
    backend = [
        line.strip()
        for line in (REPO_ROOT / "backend" / "requirements.txt").read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    dev_only = {"pytest", "pytest-cov", "ruff", "mypy"}
    assert lines == [line for line in backend if line.split("==")[0].lower() not in dev_only]


def test_engine_uses_nullpool_when_vercel(monkeypatch):
    backend_dir = REPO_ROOT / "backend"
    env = {
        **os.environ,
        "VERCEL": "1",
        "DATABASE_URL": f"sqlite:///{backend_dir}/vercel-pool-probe.db",
        "SECRET_KEY": "zeroout-test-only-secret-key-0123456789abcdef-XYZ!",
    }
    # The probe engine is lazy (no connection is opened), so the probe
    # .db path is never created on disk.
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.database.session import engine;"
            "print(type(engine.pool).__name__)",
        ],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
    assert probe.stdout.strip().splitlines()[-1] == "NullPool"
    assert not (backend_dir / "vercel-pool-probe.db").exists()


def test_app_import_does_not_load_heavy_ml_stack():
    """Cold-start probe: importing the app must not import numpy/sklearn/
    ortools/scipy (they lazy-load on first forecast/solver use), so a
    frozen Vercel instance wakes fast for non-ML requests."""
    backend_dir = REPO_ROOT / "backend"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{backend_dir}/lazy-import-probe.db",
        "SECRET_KEY": "zeroout-test-only-secret-key-0123456789abcdef-XYZ!",
    }
    env.pop("VERCEL", None)
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import app.main;"
            "print('numpy' in sys.modules, 'sklearn' in sys.modules, "
            "'ortools' in sys.modules, 'scipy' in sys.modules)",
        ],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
    assert probe.stdout.strip().splitlines()[-1] == "False False False False"
    assert not (backend_dir / "lazy-import-probe.db").exists()


def test_worker_run_inline_completes_without_thread():
    worker = PredictionBackgroundWorker()
    session = MagicMock()
    session.query.return_value.count.return_value = 0
    before = {t.name for t in threading.enumerate()}

    job = worker.run_inline(
        runner=lambda _db: [1, 2, 3],
        session_factory=lambda: session,
        facility_id=7,
        medicine_id=9,
    )

    assert job["status"] == "completed"
    assert job["last_count"] == 3
    assert job["facility_id"] == 7 and job["medicine_id"] == 9
    assert worker.get_job(job["job_id"]) == job
    assert worker.get_status()["status"] == "completed"
    assert worker.get_status()["is_running"] is False
    session.close.assert_called_once()
    assert {t.name for t in threading.enumerate()} == before


def test_vercel_predictions_run_inline_without_background_thread(client, monkeypatch):
    from app.services.prediction_worker import prediction_worker

    monkeypatch.setenv("VERCEL", "1")
    submitted: list[object] = []
    monkeypatch.setattr(
        prediction_worker, "submit", lambda **_kw: submitted.append(True) or "must-not-be-used"
    )
    monkeypatch.setattr(
        prediction_worker, "trigger", lambda *_a, **_kw: submitted.append(True) or True
    )
    before = [t.name for t in threading.enumerate() if t.name == "zeroout-prediction-warmup"]

    login = client.post(
        "/api/auth/login",
        json={"email": "network@zeroout.ai", "password": "TestDemoPassword!26"},
        headers={"X-Token-Response": "bearer"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = client.post("/api/predictions/run", headers=headers, json={"facility_id": 1})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"]
    # Inline execution: the persisted job is already completed in the 200 response.
    assert body["status"] == "completed"
    assert body["predictions_count"] > 0
    assert submitted == []
    after = [t.name for t in threading.enumerate() if t.name == "zeroout-prediction-warmup"]
    assert after == before

    status = client.get(
        f"/api/predictions/status?job_id={body['id']}", headers=headers
    )
    assert status.status_code == 200, status.text
    payload = status.json()
    assert payload["status"] == "completed"
    assert payload["job"]["id"] == body["id"]
    assert payload["job"]["status"] == "completed"
    assert payload["job"]["facility_id"] == 1
    assert payload["persisted_predictions"] > 0


def test_lifespan_on_vercel_warms_inline_once_without_thread(monkeypatch):
    from app import main as main_mod

    monkeypatch.setenv("VERCEL", "1")
    calls: dict[str, list[object]] = {"trigger": [], "run_inline": [], "shutdown": []}

    def fake_run_inline(*_args, **_kwargs):
        calls["run_inline"].append(True)
        return {
            "job_id": "inline-job",
            "status": "completed",
            "last_count": 3,
            "attempts": 1,
            "last_error": None,
            "facility_id": None,
            "medicine_id": None,
        }

    monkeypatch.setattr(
        main_mod.prediction_worker, "trigger", lambda *a, **kw: calls["trigger"].append((a, kw)) or True
    )
    monkeypatch.setattr(main_mod.prediction_worker, "run_inline", fake_run_inline)
    monkeypatch.setattr(
        main_mod.prediction_worker,
        "shutdown",
        lambda timeout=2.0: calls["shutdown"].append(timeout),
    )

    fake_db = MagicMock()
    fake_db.query.return_value.count.return_value = 0
    monkeypatch.setattr(main_mod, "SessionLocal", lambda: fake_db)
    monkeypatch.setattr(
        main_mod,
        "initialize_database",
        lambda db, **_kw: {"facilities": 12, "users": 4},
    )

    async def run_lifespan():
        async with lifespan(main_app):
            pass

    asyncio.run(run_lifespan())
    assert calls["run_inline"] == [True]
    assert calls["trigger"] == []
    assert calls["shutdown"] == []
    fake_db.close.assert_called_once()
