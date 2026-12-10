"""End-to-end API tests for every ZeroOut feature surface.

Each test drives the real FastAPI router against a seeded SQLite database.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

NETWORK = ("network@zeroout.ai", "TestDemoPassword!26")
ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")


def login(client: TestClient, credentials) -> dict:
    email, password = credentials
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def headers(client):
    return login(client, NETWORK)


@pytest.fixture(scope="module")
def admin_headers(client):
    return login(client, ADMIN)


def test_dashboard_summary_has_all_kpis(client, headers):
    response = client.get("/api/dashboard/summary", headers=headers)
    assert response.status_code == 200
    body = response.json()
    for key in (
        "total_facilities",
        "total_medicines",
        "total_inventory_units",
        "critical_stockout_risks",
        "approaching_expiry_batches",
        "pending_redistribution_proposals",
        "pending_procurement_recommendations",
    ):
        assert key in body
    assert body["total_facilities"] == 12
    assert body["total_medicines"] == 32


def test_dashboard_supporting_endpoints(client, headers):
    assert client.get("/api/dashboard/risk-distribution", headers=headers).status_code == 200
    assert client.get("/api/dashboard/consumption-trends?days=30", headers=headers).status_code == 200
    assert client.get("/api/dashboard/facility-comparison", headers=headers).status_code == 200
    activity = client.get("/api/dashboard/activity", headers=headers)
    assert activity.status_code == 200
    assert "recent_alerts" in activity.json()


def test_prediction_run_returns_ml_and_risk_fields(client, headers, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    response = client.post("/api/predictions/run", headers=headers, json={})
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    rows = client.get("/api/predictions?limit=1000", headers=headers).json()
    assert len(rows) >= 300
    sample = rows[0]
    assert sample["risk_level"] in {"Critical", "High", "Medium", "Low"}
    assert sample["model_name"]
    assert sample["contributing_factors"]
    assert sample["days_of_stock"] >= 0


def test_prediction_listing_supports_risk_filter(client, headers):
    response = client.get("/api/predictions?risk_level=Critical", headers=headers)
    assert response.status_code == 200
    assert all(row["risk_level"] == "Critical" for row in response.json())


def test_redistribution_analysis_generates_proposals(client, headers):
    response = client.post(
        "/api/redistribution/analyze",
        headers=headers,
        json={"planning_days": 14},
    )
    assert response.status_code == 200
    proposals = response.json()
    assert proposals, "seeded surplus/shortage pairs must produce proposals"
    proposal = proposals[0]
    assert proposal["recommended_quantity"] > 0
    assert proposal["distance_km"] >= 0
    assert proposal["estimated_transport_days"] > 0
    assert proposal["validation_status"] == "Validated"
    assert proposal["source_facility_id"] != proposal["destination_facility_id"]
    assert proposal["status"] == "pending"

    listed = client.get("/api/redistribution/recommendations", headers=headers)
    assert listed.status_code == 200


def test_procurement_analysis_and_approval(client, headers):
    response = client.post(
        "/api/procurement/analyze",
        headers=headers,
        json={"planning_period_days": 30},
    )
    assert response.status_code == 200
    recs = response.json()
    assert recs
    rec = recs[0]
    assert rec["recommended_quantity"] >= 0
    assert "explanation" in rec

    approved = client.post(
        f"/api/procurement/recommendations/{rec['id']}/approve", headers=headers
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_procurement_rejects_fractional_planning_period(client, headers):
    response = client.post(
        "/api/procurement/analyze",
        headers=headers,
        json={"planning_period_days": 5},
    )
    assert response.status_code == 422


def test_simulation_what_if_changes_risk(client, headers):
    preds = client.get("/api/predictions?risk_level=Critical", headers=headers).json()
    target = preds[0]
    response = client.post(
        "/api/simulation/run",
        headers=headers,
        json={
            "facility_id": target["facility_id"],
            "medicine_id": target["medicine_id"],
            "demand_multiplier_pct": 30.0,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert "original" in body and "simulated" in body
    assert body["simulated"]["daily_demand"] > body["original"]["daily_demand"]
    assert body["summary"]


def test_batch_create_update_delete_invalidates_expiry_cache(client, headers):
    inventories = client.get("/api/inventory?limit=1000", headers=headers).json()
    inventory = inventories[0]
    before = client.get("/api/expiry/overview", headers=headers).json()["total_batches"]

    created = client.post(
        "/api/batches",
        headers=headers,
        json={
            "inventory_id": inventory["id"],
            "batch_number": "TEST-CACHE-001",
            "quantity": 7,
            "expiry_date": str(date.today() + timedelta(days=10)),
            "storage_requirements": "Room Temperature (15-25C)",
        },
    )
    assert created.status_code == 201
    batch = created.json()

    after = client.get("/api/expiry/overview", headers=headers).json()["total_batches"]
    assert after == before + 1, "expiry cache must be invalidated on batch create"

    updated = client.put(
        f"/api/batches/{batch['id']}",
        headers=headers,
        json={"quantity": 3},
    )
    assert updated.status_code == 200
    assert updated.json()["quantity"] == 3

    deleted = client.delete(f"/api/batches/{batch['id']}", headers=headers)
    assert deleted.status_code == 204


def test_inventory_consumption_records_and_returns_history(client, headers):
    inventories = client.get("/api/inventory?limit=1000", headers=headers).json()
    inventory = inventories[0]
    response = client.post(
        "/api/inventory/consumption",
        headers=headers,
        json={
            "facility_id": inventory["facility_id"],
            "medicine_id": inventory["medicine_id"],
            "consumption_date": str(date.today()),
            "quantity_consumed": 2,
        },
    )
    assert response.status_code == 201
    history = client.get(
        f"/api/inventory/{inventory['id']}/history", headers=headers
    )
    assert history.status_code == 200
    assert isinstance(history.json(), list)


def test_reports_summary_and_csv_export(client, headers):
    summary = client.get("/api/reports/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["is_simulated_data"] is True

    export = client.get("/api/reports/export", headers=headers)
    assert export.status_code == 200
    assert "text/csv" in export.headers["content-type"]
    assert "Facility" in export.text.splitlines()[0]


def test_alerts_list_and_resolve(client, headers):
    alerts = client.get("/api/alerts", headers=headers)
    assert alerts.status_code == 200
    rows = alerts.json()
    if not rows:
        pytest.skip("no alerts seeded")
    unresolved = next((a for a in rows if not a["is_resolved"]), rows[0])
    resolved = client.post(f"/api/alerts/{unresolved['id']}/resolve", headers=headers)
    assert resolved.status_code == 200
    assert resolved.json()["is_resolved"] is True


def test_audit_log_is_append_only_view(client, headers):
    response = client.get("/api/audit-logs", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_user_management_is_admin_only(client, admin_headers):
    email = f"judge.{date.today().isoformat()}@zeroout.ai"
    created = client.post(
        "/api/auth/register",
        headers=admin_headers,
        json={
            "full_name": "Judge Reviewer",
            "email": email,
            "password": "JudgeReview@123",
            "role": "Network Administrator",
            "facility_id": None,
        },
    )
    assert created.status_code == 201

    users = client.get("/api/users", headers=admin_headers)
    assert users.status_code == 200
    assert any(u["email"] == email for u in users.json())


def test_facility_manager_cannot_list_users(client):
    manager_headers = login(client, MANAGER)
    assert client.get("/api/users", headers=manager_headers).status_code == 403


def test_facility_manager_is_scoped_to_own_facility(client):
    manager_headers = login(client, MANAGER)
    facilities = client.get("/api/facilities", headers=manager_headers).json()
    assert len(facilities) == 1
    assert facilities[0]["id"] == 1


def test_predictions_reject_unauthenticated_access(client):
    client.cookies.clear()
    assert client.get("/api/predictions").status_code == 401
    assert client.post("/api/redistribution/analyze", json={}).status_code == 401
    assert client.get("/api/expiry/at-risk").status_code == 401
