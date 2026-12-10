"""Phase B hardening proofs: prod reset guard, CSV injection, role gates,
dashboard activity scope."""

from fastapi.testclient import TestClient

from app.api.reports import escape_csv_cell
from app.core.config import get_settings

SYSADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
PROCUREMENT = ("procurement@zeroout.ai", "TestDemoPassword!26")
FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")


def _bearer(client: TestClient, credentials) -> dict:
    resp = client.post(
        "/api/auth/login",
        json={"email": credentials[0], "password": credentials[1]},
        headers={"X-Token-Response": "bearer"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_production_reset_demo_is_forbidden_and_users_untouched(client: TestClient, monkeypatch):
    headers = _bearer(client, SYSADMIN)
    users_before = client.get("/api/users?limit=1000", headers=headers).json()

    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "production")
    monkeypatch.setattr(get_settings(), "ALLOW_DEMO_SEED", "false")

    resp = client.post("/api/admin/reset-demo", headers=headers)
    assert resp.status_code == 403

    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "development")
    users_after = client.get("/api/users?limit=1000", headers=headers).json()
    assert [u["email"] for u in users_after] == [u["email"] for u in users_before]


def test_csv_formula_cells_are_escaped():
    assert escape_csv_cell("=2+5+cmd") == "'=2+5+cmd"
    assert escape_csv_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert escape_csv_cell("-2+3") == "'-2+3"
    assert escape_csv_cell("@2+3") == "'@2+3"
    assert escape_csv_cell("\t=cmd") == "'\t=cmd"
    assert escape_csv_cell("\r=cmd") == "'\r=cmd"
    assert escape_csv_cell("Plain Medicine") == "Plain Medicine"
    assert escape_csv_cell(42) == 42
    assert escape_csv_cell(None) is None


def test_procurement_officer_cannot_mutate_inventory_directly(client: TestClient):
    headers = _bearer(client, PROCUREMENT)
    facilities = client.get("/api/facilities?limit=1", headers=headers).json()
    medicines = client.get("/api/medicines?limit=1", headers=headers).json()
    resp = client.post(
        "/api/inventory",
        headers=headers,
        json={
            "facility_id": facilities[0]["id"],
            "medicine_id": medicines[0]["id"],
            "total_quantity": 10,
        },
    )
    assert resp.status_code == 403


def test_dashboard_activity_hides_audit_logs_from_facility_manager(client: TestClient):
    headers = _bearer(client, FACILITY_MANAGER)
    resp = client.get("/api/dashboard/activity", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["recent_audit_logs"] == []
    assert isinstance(body["recent_alerts"], list)


def test_redistribution_weights_reject_non_finite():
    import pytest
    from pydantic import ValidationError

    from app.schemas import RedistributionAnalyzeRequest

    with pytest.raises(ValidationError):
        RedistributionAnalyzeRequest(weight_transport_cost=float("inf"))
    with pytest.raises(ValidationError):
        RedistributionAnalyzeRequest(weight_unmet_demand=float("nan"))
    ok = RedistributionAnalyzeRequest(weight_expiry_saving=1000.0)
    assert ok.weight_expiry_saving == 1000.0


def _medicine_id(client: TestClient, headers: dict, code: str) -> int:
    meds = client.get("/api/medicines?limit=1000", headers=headers).json()
    return next(m["id"] for m in meds if m["medicine_code"] == code)


def test_simulation_donor_rule_uses_real_constraints(client: TestClient):
    headers = _bearer(client, ("network@zeroout.ai", "TestDemoPassword!26"))
    med_x = _medicine_id(client, headers, "MED-X")
    med_y = _medicine_id(client, headers, "MED-Y")
    facilities = client.get("/api/facilities?limit=1000", headers=headers).json()
    fac_a = next(f for f in facilities if f["facility_code"] == "FAC-A")["id"]

    sim_y = client.post(
        "/api/simulation/run",
        headers=headers,
        json={"facility_id": fac_a, "medicine_id": med_y, "demand_multiplier_pct": 30.0},
    )
    assert sim_y.status_code == 200, sim_y.text
    assert sim_y.json()["simulated"]["redistribution_possible"] is False

    sim_x = client.post(
        "/api/simulation/run",
        headers=headers,
        json={"facility_id": fac_a, "medicine_id": med_x, "demand_multiplier_pct": 30.0},
    )
    assert sim_x.status_code == 200, sim_x.text
    simulated = sim_x.json()["simulated"]
    assert simulated["demand_source"] in ("prediction", "consumption_history", "override")
    assert simulated["redistribution_possible"] is True
    assert simulated["suggested_transfer_qty"] > 0
    assert "Facility B" in (simulated["suggested_donor_facility"] or "")


def test_zero_demand_prediction_dos_is_none(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    import uuid as _uuid

    headers = _bearer(client, SYSADMIN)
    facilities = client.get("/api/facilities?limit=1", headers=headers).json()
    fac_id = facilities[0]["id"]
    code = f"ZD-{_uuid.uuid4().hex[:8]}"
    created = client.post(
        "/api/medicines",
        headers=headers,
        json={
            "medicine_name": "Zero Demand Medicine",
            "generic_name": "Zero Demand Generic",
            "medicine_code": code,
            "category": "Test",
            "unit": "unit",
            "criticality": "Standard",
            "minimum_safety_stock": 5,
            "unit_price": 1.0,
            "storage_requirements": "Room Temperature (15-25C)",
        },
    )
    assert created.status_code == 201, created.text
    med_id = created.json()["id"]
    inv = client.post(
        "/api/inventory",
        headers=headers,
        json={"facility_id": fac_id, "medicine_id": med_id, "total_quantity": 50},
    )
    assert inv.status_code == 201, inv.text

    run = client.post(
        "/api/predictions/run",
        headers=headers,
        json={"facility_id": fac_id, "medicine_id": med_id},
    )
    assert run.status_code == 200, run.text
    assert run.json()["predictions_count"] >= 1
    rows = client.get(
        f"/api/predictions?facility_id={fac_id}&medicine_id={med_id}", headers=headers
    ).json()
    assert rows
    assert rows[0]["days_of_stock"] is None
    assert rows[0]["predicted_daily_demand"] == 0.0
