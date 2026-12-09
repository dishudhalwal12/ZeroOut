"""Production seeding guard, cookie session rotation/revocation, password
policy and account lockout (Phase 1 audit proofs)."""

import os
import tempfile
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import verify_password
from app.database.base import Base
from app.models import User
from app.utils.seed import initialize_database, should_seed_demo

SYSADMIN = ("sysadmin@zeroout.ai", "ZeroOutAdmin!26")
NETWORK = ("network@zeroout.ai", "ZeroOutNetwork!26")


def _fresh_session():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    return engine, path, session


def test_should_seed_demo_policy():
    assert should_seed_demo("development", False) is True
    assert should_seed_demo("production", False) is False
    assert should_seed_demo("production", True) is True


def test_production_without_demo_seed_refuses_default_accounts():
    engine, path, db = _fresh_session()
    try:
        result = initialize_database(
            db,
            environment="production",
            allow_demo_seed=False,
            admin_email="root@hospital.example",
            admin_password="ProdBootstrap!26",
        )
        assert result["status"] == "admin_bootstrapped"
        users = db.query(User).all()
        assert [u.email for u in users] == ["root@hospital.example"]
        assert users[0].role == "System Administrator"
        # The old default demo credential must NOT work for the bootstrap admin.
        assert verify_password("Admin@1234", users[0].password_hash) is False
        assert verify_password("ProdBootstrap!26", users[0].password_hash) is True
        assert db.query(User).filter(User.email == "sysadmin@zeroout.ai").first() is None
    finally:
        db.close()
        engine.dispose()
        os.remove(path)


def test_production_without_admin_env_fails_cleanly():
    engine, path, db = _fresh_session()
    try:
        with pytest.raises(RuntimeError):
            initialize_database(
                db,
                environment="production",
                allow_demo_seed=False,
                admin_email="",
                admin_password="",
            )
        assert db.query(User).count() == 0
        with pytest.raises(RuntimeError):
            initialize_database(
                db,
                environment="production",
                allow_demo_seed=False,
                admin_email="root@hospital.example",
                admin_password="short",
            )
        assert db.query(User).count() == 0
    finally:
        db.close()
        engine.dispose()
        os.remove(path)


def _login(client: TestClient, credentials):
    email, password = credentials
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response


def test_login_sets_httponly_samesite_cookies(client: TestClient):
    response = _login(client, NETWORK)
    header = str(response.headers).lower()
    assert "httponly" in header
    assert "samesite=lax" in header
    assert response.json()["access_token"]


def test_refresh_rotation_and_logout_revocation(client: TestClient):
    login_resp = _login(client, NETWORK)
    old_refresh = login_resp.json()["refresh_token"]
    assert old_refresh

    refreshed = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200, refreshed.text
    new_refresh = refreshed.json()["refresh_token"]
    new_access = refreshed.json()["access_token"]
    assert new_refresh != old_refresh

    # Rotated (already-used) refresh token is rejected.
    reused = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401

    # Logout revokes the active refresh token and the presented access jti.
    client.cookies.clear()
    logout = client.post(
        "/api/auth/logout",
        json={"refresh_token": new_refresh},
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert logout.status_code == 200, logout.text

    after_logout = client.post("/api/auth/refresh", json={"refresh_token": new_refresh})
    assert after_logout.status_code == 401

    client.cookies.clear()
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.status_code == 401


def test_cookie_auth_and_bearer_fallback(client: TestClient):
    client.cookies.clear()
    login_resp = _login(client, NETWORK)
    # Cookie-only request (no Authorization header).
    me_cookie = client.get("/api/auth/me")
    assert me_cookie.status_code == 200, me_cookie.text
    # Bearer fallback for API/CLI clientsStill works.
    token = login_resp.json()["access_token"]
    me_bearer = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_bearer.status_code == 200


def test_short_login_password_returns_422(client: TestClient):
    response = client.post(
        "/api/auth/login", json={"email": "network@zeroout.ai", "password": "abc1"}
    )
    assert response.status_code == 422


def test_admin_creation_requires_12_char_password(client: TestClient):
    admin = _login(client, SYSADMIN)
    headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    response = client.post(
        "/api/auth/register",
        headers=headers,
        json={
            "full_name": "Short Admin",
            "email": f"short-admin-{uuid.uuid4().hex[:8]}@zeroout.ai",
            "password": "AdminShort1",
            "role": "System Administrator",
        },
    )
    assert response.status_code == 422


def test_account_lockout_after_repeated_bad_logins(client: TestClient):
    admin = _login(client, SYSADMIN)
    headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    email = f"lockout-{uuid.uuid4().hex[:8]}@zeroout.ai"
    created = client.post(
        "/api/auth/register",
        headers=headers,
        json={
            "full_name": "Lockout Probe",
            "email": email,
            "password": "Disposable!26",
            "role": "Facility Manager",
        },
    )
    assert created.status_code == 201, created.text

    client.cookies.clear()
    statuses = []
    for _ in range(5):
        resp = client.post(
            "/api/auth/login", json={"email": email, "password": "WrongPass!26"}
        )
        statuses.append(resp.status_code)
    assert statuses[:4] == [401, 401, 401, 401]
    assert statuses[4] == 429

    # Even the correct password is refused while locked out.
    locked = client.post(
        "/api/auth/login", json={"email": email, "password": "Disposable!26"}
    )
    assert locked.status_code == 429
