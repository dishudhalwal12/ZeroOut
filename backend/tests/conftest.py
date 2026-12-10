"""Shared pytest fixtures for the ZeroOut backend suite.

Every module gets an isolated SQLite database seeded with the deterministic
demo dataset, and the API rate limiter is disabled unless a test explicitly
enables it (so unrelated tests are not throttled).
"""

import os
import tempfile

# Point the application's bootstrap engine at a temp directory *before* the app
# is imported, so `pytest` never creates zeroout.db in the repository root.
_BOOTSTRAP_DIR = tempfile.mkdtemp(prefix="zeroout-bootstrap-")
os.environ.setdefault(
    "DATABASE_URL", f"sqlite:///{os.path.join(_BOOTSTRAP_DIR, 'bootstrap.db')}"
)
# Explicit test-only secret fixture: the app has no hardcoded SECRET_KEY
# fallback, so the suite supplies its own (>32 chars, high entropy).
os.environ.setdefault(
    "SECRET_KEY", "zeroout-test-only-secret-key-0123456789abcdef-XYZ!"
)
# Test-only demo-seed password fixture: seed.py reads DEMO_SEED_PASSWORD for
# its sandbox users (random per boot in real deployments; the browser uses
# server-gated demo-login instead). Defined here only, before app import.
TEST_DEMO_PASSWORD = "TestDemoPassword!26"
os.environ.setdefault("DEMO_SEED_PASSWORD", TEST_DEMO_PASSWORD)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import limiter
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.utils.seed import seed_database

FACILITY_MANAGER = ("manager.a@zeroout.ai", TEST_DEMO_PASSWORD)
NETWORK_ADMIN = ("network@zeroout.ai", TEST_DEMO_PASSWORD)
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", TEST_DEMO_PASSWORD)
PROCUREMENT_OFFICER = ("procurement@zeroout.ai", TEST_DEMO_PASSWORD)


@pytest.fixture(scope="module")
def client():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    seed_database(db, force_reset=False)
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture(autouse=True)
def disable_rate_limiter():
    """Keep unrelated tests deterministic; the limiter test re-enables it."""
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture
def rate_limiter_enabled():
    limiter.reset()
    limiter.enabled = True
    yield
    limiter.enabled = False
    limiter.reset()


def login(client: TestClient, credentials) -> dict:
    """Authenticate via real httpOnly cookies (matching the SPA).

    Returns an empty header dict: the session lives in the client's cookie
    jar. Tests that need an explicit Bearer token opt in per-request with
    the ``X-Token-Response: bearer`` header.
    """
    email, password = credentials
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    assert "access_token" not in response.json()
    assert "refresh_token" not in response.json()
    return {}


@pytest.fixture
def auth(client):
    """Return a callable that logs in and returns an Authorization header."""

    def _auth(credentials):
        return login(client, credentials)

    return _auth
