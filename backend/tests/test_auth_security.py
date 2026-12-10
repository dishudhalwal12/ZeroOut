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

SYSADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
NETWORK = ("network@zeroout.ai", "TestDemoPassword!26")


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
        # Bootstrap admin must rotate the bootstrap password on first login.
        assert users[0].must_change_password is True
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


def _login(client: TestClient, credentials, bearer: bool = False):
    email, password = credentials
    headers = {"X-Token-Response": "bearer"} if bearer else None
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response


def _bearer_headers(client: TestClient, credentials) -> dict:
    resp = _login(client, credentials, bearer=True)
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_login_sets_httponly_samesite_cookies(client: TestClient):
    response = _login(client, NETWORK)
    header = str(response.headers).lower()
    assert "httponly" in header
    assert "samesite=lax" in header


def test_default_login_and_refresh_bodies_contain_no_tokens(client: TestClient):
    client.cookies.clear()
    login_resp = _login(client, NETWORK)
    body = login_resp.json()
    assert "access_token" not in body
    assert "refresh_token" not in body
    assert body["token_type"] == "cookie"
    assert body["user"]["email"] == NETWORK[0]

    refreshed = client.post("/api/auth/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    refresh_body = refreshed.json()
    assert "access_token" not in refresh_body
    assert "refresh_token" not in refresh_body
    assert refresh_body["token_type"] == "cookie"


def test_refresh_rotation_and_logout_revocation(client: TestClient):
    login_resp = _login(client, NETWORK, bearer=True)
    old_refresh = login_resp.json()["refresh_token"]
    assert old_refresh

    refreshed = client.post(
        "/api/auth/refresh",
        json={"refresh_token": old_refresh},
        headers={"X-Token-Response": "bearer"},
    )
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
    login_resp = _login(client, NETWORK, bearer=True)
    # Cookie-only request (no Authorization header).
    me_cookie = client.get("/api/auth/me")
    assert me_cookie.status_code == 200, me_cookie.text
    # Bearer fallback for API/CLI clients still works.
    token = login_resp.json()["access_token"]
    me_bearer = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_bearer.status_code == 200


def test_short_login_password_returns_422(client: TestClient):
    response = client.post(
        "/api/auth/login", json={"email": "network@zeroout.ai", "password": "abc1"}
    )
    assert response.status_code == 422


def test_admin_creation_requires_12_char_password(client: TestClient):
    headers = _bearer_headers(client, SYSADMIN)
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
    headers = _bearer_headers(client, SYSADMIN)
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


def test_refresh_rate_limit_returns_429(client: TestClient, rate_limiter_enabled):
    statuses = []
    for _ in range(31):
        resp = client.post("/api/auth/refresh", json={"refresh_token": "invalid-token"})
        statuses.append(resp.status_code)
    assert statuses[:30] == [401] * 30
    assert statuses[30] == 429


def test_logout_with_bearer_refresh_token_revokes_it(client: TestClient):
    login_resp = _login(client, NETWORK, bearer=True)
    refresh_token = login_resp.json()["refresh_token"]
    client.cookies.clear()
    logout = client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {refresh_token}"},
    )
    assert logout.status_code == 200, logout.text
    reused = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert reused.status_code == 401


def test_typeless_or_jtiless_jwt_is_rejected(client: TestClient):
    import jwt as pyjwt

    from app.core.config import get_settings

    secret = get_settings().SECRET_KEY
    # Valid signature + expiry but no type/jti claims -> must fail closed.
    typeless = pyjwt.encode({"sub": "1"}, secret, algorithm="HS256")
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {typeless}"})
    assert resp.status_code == 401
    typed_no_jti = pyjwt.encode({"sub": "1", "type": "access"}, secret, algorithm="HS256")
    resp2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {typed_no_jti}"})
    assert resp2.status_code == 401
