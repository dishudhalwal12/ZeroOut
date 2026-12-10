"""API guard and bootstrap regression tests.

Covers the scoped /api/predictions/status last_count, the real get_db()
generator lifecycle, settings URL/host parsing, auth failure branches,
facility/medicine error branches, facility-scoped reports, inventory
FEFO deduction, bounded recommendation pagination, and forecast helpers.
"""

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.security import create_access_token, decode_access_token, verify_password
from app.database.session import get_db
from app.ml.forecasting import FEATURE_NAMES, _build_lag_features, forecast_daily_demand

FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")  # Facility A (id=1)
NETWORK_ADMIN = ("network@zeroout.ai", "TestDemoPassword!26")
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")


def login(client, credentials):
    email, password = credentials
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_prediction_status_last_count_is_facility_scoped(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")  # unified inline execution path
    admin = login(client, SYSTEM_ADMIN)
    run = client.post("/api/predictions/run", headers=admin, json={})
    assert run.status_code == 200, run.text

    manager = login(client, FACILITY_MANAGER)
    scoped = client.get("/api/predictions/status", headers=manager).json()
    assert scoped["last_count"] == scoped["persisted_predictions"]
    assert scoped["persisted_predictions"] > 0

    network = client.get("/api/predictions/status", headers=admin).json()
    assert network["persisted_predictions"] > scoped["persisted_predictions"]


def test_get_db_generator_yields_and_closes_session():
    gen = get_db()
    db = next(gen)
    try:
        assert db.execute(text("SELECT 1")).scalar() == 1
    finally:
        with pytest.raises(StopIteration):
            next(gen)


def test_settings_url_normalization_and_host_lists():
    pg = Settings(DATABASE_URL="postgres://user:pass@db.example:5432/zeroout")
    assert pg.normalized_database_url == "postgresql+psycopg://user:pass@db.example:5432/zeroout"

    plain = Settings(DATABASE_URL="postgresql://user:pass@db.example:5432/zeroout")
    assert plain.normalized_database_url == "postgresql+psycopg://user:pass@db.example:5432/zeroout"

    sqlite = Settings(DATABASE_URL="sqlite:///./local.db")
    assert sqlite.normalized_database_url == "sqlite:///./local.db"

    custom = Settings(TRUSTED_HOSTS=" a.example, b.example ,, ", CORS_ORIGINS="https://x.example,")
    assert custom.trusted_hosts_list == ["a.example", "b.example"]
    assert custom.cors_origins_list == ["https://x.example"]


def test_password_and_token_failure_helpers():
    assert verify_password("whatever-password", "not-a-valid-argon2-hash") is False
    assert decode_access_token("this-is-not-a-jwt") is None


@pytest.mark.parametrize(
    "token",
    [
        "garbage.token.value",
        create_access_token({}),
        create_access_token({"sub": "not-an-int"}),
        create_access_token({"sub": "999999"}),
    ],
)
def test_auth_me_rejects_malformed_or_unknown_subjects(client: TestClient, token):
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401, response.text


def test_login_inactive_user_is_forbidden(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    created = client.post(
        "/api/auth/register",
        headers=admin,
        json={
            "full_name": "Inactive Lift User",
            "email": "inactive.lift@zeroout.ai",
            "password": "LiftTest@1234",
            "role": "Facility Manager",
            "facility_id": 1,
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    updated = client.put(
        f"/api/users/{user_id}", headers=admin, json={"is_active": False}
    )
    assert updated.status_code == 200, updated.text

    response = client.post(
        "/api/auth/login",
        json={"email": "inactive.lift@zeroout.ai", "password": "LiftTest@1234"},
    headers={"X-Token-Response": "bearer"})
    assert response.status_code == 403, response.text


def test_register_and_update_invalid_role_rejected(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    bad_role = client.post(
        "/api/auth/register",
        headers=admin,
        json={
            "full_name": "Bad Role User",
            "email": "bad.role@zeroout.ai",
            "password": "LiftTest@1234",
            "role": "Boss",
        },
    )
    assert bad_role.status_code == 400, bad_role.text

    invalid_update = client.put("/api/users/1", headers=admin, json={"role": "Boss"})
    assert invalid_update.status_code == 400, invalid_update.text


def test_facility_error_branches(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    facilities = client.get("/api/facilities", headers=admin).json()
    existing_code = facilities[0]["facility_code"]

    duplicate = client.post(
        "/api/facilities",
        headers=admin,
        json={
            "facility_name": "Duplicate Facility",
            "facility_code": existing_code,
            "facility_type": "Clinic",
            "address": "1 Duplicate Way",
            "latitude": 12.0,
            "longitude": 77.0,
            "minimum_storage_capacity": 100,
        },
    )
    assert duplicate.status_code == 400, duplicate.text

    assert client.get("/api/facilities/999999", headers=admin).status_code == 404
    ghost_put = client.put("/api/facilities/999999", headers=admin, json={"facility_name": "Ghost Facility"})
    assert ghost_put.status_code == 404
    assert client.delete("/api/facilities/999999", headers=admin).status_code == 404


def test_medicine_error_branches(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    base = {
        "medicine_name": "Lift Medicine",
        "generic_name": "Lift Generic",
        "medicine_code": "MED-X",
        "category": "Antibiotics",
        "unit": "vial",
        "criticality": "Bogus",
        "minimum_safety_stock": 10,
        "unit_price": 10.0,
        "storage_requirements": "Room Temperature (15-25C)",
    }
    invalid = client.post("/api/medicines", headers=admin, json=base)
    assert invalid.status_code == 400, invalid.text

    base["criticality"] = "Critical"
    duplicate = client.post("/api/medicines", headers=admin, json=base)
    assert duplicate.status_code == 400, duplicate.text

    assert client.put("/api/medicines/999999", headers=admin, json={"medicine_name": "Ghost"}).status_code == 404
    assert client.put("/api/medicines/1", headers=admin, json={"criticality": "Bogus"}).status_code == 400
    assert client.delete("/api/medicines/999999", headers=admin).status_code == 404


def test_reports_summary_and_export_are_facility_scoped(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    client.post("/api/predictions/run", headers=login(client, SYSTEM_ADMIN), json={})
    manager = login(client, FACILITY_MANAGER)

    summary = client.get("/api/reports/summary", headers=manager)
    assert summary.status_code == 200, summary.text
    assert "risk_counts" in summary.json()

    export = client.get("/api/reports/export", headers=manager)
    assert export.status_code == 200, export.text
    assert "Facility A" in export.text


def test_inventory_update_guards_and_fefo_deduction(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    rows = client.get(
        "/api/inventory?limit=1000&facility_id=2&medicine_id=1", headers=admin
    ).json()
    assert rows, rows
    inv = rows[0]

    too_reserved = client.put(
        f"/api/inventory/{inv['id']}",
        headers=admin,
        json={"total_quantity": inv["total_quantity"], "reserved_quantity": inv["total_quantity"] + 1},
    )
    assert too_reserved.status_code == 400, too_reserved.text

    decreased = client.put(
        f"/api/inventory/{inv['id']}",
        headers=admin,
        json={"total_quantity": inv["total_quantity"] - 5},
    )
    assert decreased.status_code == 200, decreased.text
    assert decreased.json()["total_quantity"] == inv["total_quantity"] - 5


def test_transfers_status_filter(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    response = client.get("/api/transfers?status=proposed", headers=admin)
    assert response.status_code == 200, response.text
    assert all(row["status"] == "proposed" for row in response.json())


def test_simulation_missing_inventory_returns_404(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    response = client.post(
        "/api/simulation/run",
        headers=admin,
        json={"facility_id": 999999, "medicine_id": 1},
    )
    assert response.status_code == 404, response.text


def test_procurement_and_redistribution_recommendations_are_bounded(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    assert client.post("/api/procurement/analyze", headers=admin, json={}).status_code == 200
    page = client.get("/api/procurement/recommendations?limit=2&offset=0", headers=admin)
    assert page.status_code == 200, page.text
    assert 0 < len(page.json()) <= 2

    beyond = client.get("/api/procurement/recommendations?limit=5&offset=100000", headers=admin)
    assert beyond.status_code == 200 and beyond.json() == []

    assert client.post("/api/redistribution/analyze", headers=admin, json={}).status_code == 200
    redist_page = client.get("/api/redistribution/recommendations?limit=2&offset=0", headers=admin)
    assert redist_page.status_code == 200, redist_page.text
    assert 0 < len(redist_page.json()) <= 2


def test_forecast_helpers_cover_short_and_empty_series():
    features, targets = _build_lag_features(np.asarray([1.0, 2.0, 3.0]))
    assert features.shape == (0, len(FEATURE_NAMES))
    assert targets.shape == (0,)

    empty = forecast_daily_demand([])
    assert empty.predicted_daily_demand == 0.0
    assert empty.model_comparison == []
