"""Session probe, server-gated demo-login, and forced password-change gate.

- GET /api/auth/session always answers 200 ({authenticated, user,
  demo_enabled}) so /login has no noisy 401s and no JS-readable cookies.
- POST /api/auth/demo-login issues httpOnly cookies with no password in
  flight, and is a hard 404 unless ALLOW_DEMO_SEED is on.
- A must_change_password=True user is 403-gated on protected routes
  (e.g. /api/dashboard/summary) until POST /api/auth/change-password.
"""

from app.core.config import get_settings
from app.core.security import hash_password
from app.models import User

NEW_USER_PASSWORD = "GateProbePass!26"
CHANGED_PASSWORD = "GateProbeNewPass!26"


def test_session_probe_unauthenticated_returns_200(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_DEMO_SEED", "false")
    monkeypatch.setattr(get_settings(), "ALLOW_PUBLIC_DEMO_LOGIN", "false")
    resp = client.get("/api/auth/session")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["authenticated"] is False
    assert body["user"] is None
    assert body["demo_enabled"] is False
    assert body["demo_roles"] == []


def test_demo_login_disabled_returns_404(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_DEMO_SEED", "false")
    monkeypatch.setattr(get_settings(), "ALLOW_PUBLIC_DEMO_LOGIN", "false")
    resp = client.post("/api/auth/demo-login", json={"role": "network_admin"})
    assert resp.status_code == 404, resp.text


def test_demo_login_enabled_issues_httponly_cookies_without_password(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_DEMO_SEED", "true")
    resp = client.post("/api/auth/demo-login", json={"role": "network_admin"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["user"]["email"] == "network@zeroout.ai"
    assert body["user"]["must_change_password"] is False
    assert "access_token" not in body  # cookie flow: no tokens in JSON body
    set_cookie = resp.headers.get("set-cookie", "")
    assert "access_token=" in set_cookie and "HttpOnly" in set_cookie
    assert "zeroout_session" not in set_cookie
    # Session probe now reports the demo user as authenticated.
    probe = client.get("/api/auth/session")
    assert probe.status_code == 200
    assert probe.json()["authenticated"] is True
    assert probe.json()["demo_enabled"] is True
    assert "network_admin" in probe.json()["demo_roles"]


def test_must_change_password_gate_end_to_end(client, auth):
    # Create a gated user directly in the module DB and log in as them.
    from app.database.session import get_db as _get_db

    session_factory = client.app.dependency_overrides[_get_db]
    db = next(session_factory())
    try:
        gated = User(
            full_name="Gate Probe User",
            email="gate.probe@zeroout.ai",
            password_hash=hash_password(NEW_USER_PASSWORD),
            role="Network Administrator",
            facility_id=None,
            is_active=True,
            must_change_password=True,
        )
        db.add(gated)
        db.commit()
        db.refresh(gated)
        gated_id = gated.id
    finally:
        db.close()

    login = client.post(
        "/api/auth/login",
        json={"email": "gate.probe@zeroout.ai", "password": NEW_USER_PASSWORD},
        headers={"X-Token-Response": "bearer"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # /me and /session stay reachable; protected routes are 403-gated.
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    blocked = client.get("/api/dashboard/summary", headers=headers)
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"] == "Password change required"

    # Wrong current password cannot clear the gate.
    wrong = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={"current_password": "not-the-password", "new_password": CHANGED_PASSWORD},
    )
    assert wrong.status_code == 401

    changed = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={"current_password": NEW_USER_PASSWORD, "new_password": CHANGED_PASSWORD},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["must_change_password"] is False

    # Gate lifted: protected routes work with the same token.
    ok = client.get("/api/dashboard/summary", headers=headers)
    assert ok.status_code == 200, ok.text
    assert gated_id


def test_seed_reconciles_legacy_sandbox_must_change_flag():
    """DBs seeded by older builds (sandbox users with the flag set) are
    reconciled to False on the next seed_database pass; fresh seeds too."""
    import os
    import tempfile

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database.base import Base
    from app.utils.seed import seed_database

    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        db = SessionLocal()
        try:
            seed_database(db, force_reset=False)
            sandbox = db.query(User).filter(User.email == "network@zeroout.ai").first()
            assert sandbox is not None and sandbox.must_change_password is False
            # Simulate a legacy row, then re-run the idempotent seed pass.
            sandbox.must_change_password = True
            db.commit()
            seed_database(db, force_reset=False)
            db.refresh(sandbox)
            assert sandbox.must_change_password is False
        finally:
            db.close()
    finally:
        engine.dispose()
        os.remove(path)


def test_demo_login_production_rejects_privileged_roles(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_DEMO_SEED", "true")
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_DEMO_LOGIN", "true")
    for role in ("system_admin", "network_admin"):
        resp = client.post("/api/auth/demo-login", json={"role": role})
        assert resp.status_code == 403, (role, resp.text)
        assert resp.json()["detail"] == "Privileged roles require credentialed authentication in production"
    probe = client.get("/api/auth/session")
    assert probe.json()["demo_roles"] == ["facility_manager", "procurement_officer"]


def test_demo_login_production_allows_only_scoped_roles_when_public_enabled(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_DEMO_LOGIN", "true")
    resp = client.post("/api/auth/demo-login", json={"role": "facility_manager"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["role"] == "Facility Manager"


def test_demo_login_production_blocks_nonprivileged_when_public_disabled(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_DEMO_LOGIN", "false")
    resp = client.post("/api/auth/demo-login", json={"role": "procurement_officer"})
    assert resp.status_code == 404, resp.text
