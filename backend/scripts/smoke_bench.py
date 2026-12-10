"""Smoke benchmark: times /health and a full prediction refresh.

In-process against a freshly seeded temp database (deterministic seed):
prints exact millisecond figures for GET /health and for a full-network
POST /api/predictions/run (inline serverless path). Exits nonzero on any
failure. Usage (from backend/):  python scripts/smoke_bench.py
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "smoke-bench-only-secret-key-0123456789abcdef!")
os.environ.setdefault("DEMO_SEED_PASSWORD", "SmokeBench!26")
os.environ["VERCEL"] = "1"  # exercise the inline serverless execution path

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.ml.forecasting import clear_forecast_cache  # noqa: E402
from app.database.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.utils.seed import seed_database  # noqa: E402


def main() -> int:
    fd, db_path = tempfile.mkstemp(suffix=".db", prefix="zeroout-smoke-")
    os.close(fd)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(bind=engine)
        TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        db = TestingSessionLocal()
        try:
            seed_database(db, force_reset=False)
        finally:
            db.close()

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app, raise_server_exceptions=True) as client:
                t0 = time.perf_counter()
                health = client.get("/health")
                health_ms = (time.perf_counter() - t0) * 1000
                assert health.status_code == 200, health.text

                login = client.post(
                    "/api/auth/login",
                    json={"email": "network@zeroout.ai", "password": "SmokeBench!26"},
                    headers={"X-Token-Response": "bearer"},
                )
                assert login.status_code == 200, login.text
                headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

                # Cold ML refresh: drop the lifespan warmup's forecast cache
                # so the timing measures real RF/GB training, not cache hits.
                clear_forecast_cache()
                t0 = time.perf_counter()
                run = client.post("/api/predictions/run", headers=headers, json={})
                refresh_ms = (time.perf_counter() - t0) * 1000
                assert run.status_code == 200, run.text
                body = run.json()
                print(f"health_ms={health_ms:.1f} status={health.status_code}")
                print(
                    f"prediction_refresh_ms={refresh_ms:.1f} http={run.status_code} "
                    f"job_status={body.get('status')} predictions_count={body.get('predictions_count')}"
                )
                return 0 if body.get("status") == "completed" else 1
        finally:
            app.dependency_overrides.clear()
    finally:
        engine.dispose()
        if os.path.exists(db_path):
            os.remove(db_path)


if __name__ == "__main__":
    raise SystemExit(main())
