import os
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.utils.seed import seed_database


@pytest.fixture(scope="module")
def client():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    test_url = f"sqlite:///{db_path}"
    engine = create_engine(test_url, connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    seed_database(db, force_reset=False)
    db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()
    if os.path.exists(db_path):
        os.remove(db_path)


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_security_auth_and_rbac(client: TestClient):
    # Unauthenticated access rejected
    assert client.get("/api/dashboard/summary").status_code == 401

    # Invalid credentials rejected
    bad = client.post(
        "/api/auth/login",
        json={"email": "network@zeroout.ai", "password": "WrongPassword"},
        headers={"X-Token-Response": "bearer"},
    )
    assert bad.status_code == 401

    # SQL injection attempt in email rejected safely
    sqli = client.post(
        "/api/auth/login",
        json={"email": "admin@x.com' OR 1=1--", "password": "x"},
        headers={"X-Token-Response": "bearer"},
    )
    assert sqli.status_code == 422  # Pydantic EmailStr validation

    # Facility Manager (Facility A) cannot access Facility B directly
    fm_headers = _login(client, "manager.a@zeroout.ai", "TestDemoPassword!26")
    cross_fac = client.get("/api/facilities/2", headers=fm_headers)
    assert cross_fac.status_code == 403

    # Facility Manager cannot approve transfers
    transfers = client.get("/api/transfers", headers=fm_headers).json()
    if transfers:
        t_id = transfers[0]["id"]
        unauth_approve = client.post(f"/api/transfers/{t_id}/approve", headers=fm_headers)
        assert unauth_approve.status_code == 403


def test_end_to_end_redistribution_and_procurement_workflow(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    net_headers = _login(client, "network@zeroout.ai", "TestDemoPassword!26")

    # 1. Run stockout predictions
    preds_resp = client.post("/api/predictions/run", json={}, headers=net_headers)
    assert preds_resp.status_code == 200
    assert preds_resp.json()["status"] == "completed"
    preds = client.get("/api/predictions?limit=1000", headers=net_headers).json()
    assert len(preds) > 0

    # Verify Medicine X at Facility A is Critical/High
    med_x_fac_a = [p for p in preds if p["medicine_code"] == "MED-X" and p["facility_id"] == 1]
    assert len(med_x_fac_a) == 1
    assert med_x_fac_a[0]["risk_level"] in ("Critical", "High")

    # 2. Run redistribution analysis
    redist_resp = client.post("/api/redistribution/analyze", json={}, headers=net_headers)
    assert redist_resp.status_code == 200
    proposals = redist_resp.json()
    med_x_props = [
        p for p in proposals
        if p["medicine_id"] == med_x_fac_a[0]["medicine_id"] and p["destination_facility_id"] == 1
    ]
    assert len(med_x_props) >= 1
    prop = med_x_props[0]
    assert prop["donor_stock_after"] >= prop["donor_safety_stock"]

    # 3. Create, Approve, Dispatch, Receive transfer
    create_t = client.post(
        "/api/transfers",
        json={
            "source_facility_id": prop["source_facility_id"],
            "destination_facility_id": prop["destination_facility_id"],
            "medicine_id": prop["medicine_id"],
            "batch_id": prop["batch_id"],
            "quantity": 15,
            "transportation_time_days": 0.5,
        },
        headers=net_headers,
    )
    assert create_t.status_code == 201
    t_id = create_t.json()["id"]

    # Approve
    app_t = client.post(f"/api/transfers/{t_id}/approve", headers=net_headers)
    assert app_t.status_code == 200
    assert app_t.json()["status"] == "approved"

    # Duplicate approval must fail
    dup_app = client.post(f"/api/transfers/{t_id}/approve", headers=net_headers)
    assert dup_app.status_code == 400

    # Dispatch & Receive
    disp_t = client.post(f"/api/transfers/{t_id}/dispatch", headers=net_headers)
    assert disp_t.status_code == 200
    assert disp_t.json()["status"] == "in_transit"

    recv_t = client.post(f"/api/transfers/{t_id}/receive", headers=net_headers)
    assert recv_t.status_code == 200
    assert recv_t.json()["status"] == "completed"

    # 4. Run procurement analysis & verify no duplicates
    proc1 = client.post("/api/procurement/analyze", json={"planning_period_days": 30}, headers=net_headers)
    assert proc1.status_code == 200
    proc2 = client.post("/api/procurement/analyze", json={"planning_period_days": 30}, headers=net_headers)
    assert proc2.status_code == 200
    all_procs = client.get("/api/procurement/recommendations", headers=net_headers).json()
    keys = [(p["facility_id"], p["medicine_id"], p["status"]) for p in all_procs if p["status"] == "pending"]
    assert len(keys) == len(set(keys))

    # 5. What-If Simulation
    sim = client.post(
        "/api/simulation/run",
        json={"facility_id": 1, "medicine_id": 1, "demand_multiplier_pct": 30},
        headers=net_headers,
    )
    assert sim.status_code == 200
    assert sim.json()["simulated"]["daily_demand"] > sim.json()["original"]["daily_demand"]

    # 6. AI Decision Assistant
    chat = client.post(
        "/api/assistant/chat",
        json={"question": "Which medicines may run out in the next seven days?"},
        headers=net_headers,
    )
    assert chat.status_code == 200
    assert "answer" in chat.json()

    # 7. Audit logs recorded
    logs = client.get("/api/audit-logs", headers=net_headers).json()
    assert any(log["action"] == "TRANSFER_COMPLETED" for log in logs)


def test_inventory_batch_reconciliation_and_transfer_guards(client: TestClient):
    net_headers = _login(client, "network@zeroout.ai", "TestDemoPassword!26")

    # Invalid transfer: zero quantity
    bad_qty = client.post(
        "/api/transfers",
        json={
            "source_facility_id": 2,
            "destination_facility_id": 1,
            "medicine_id": 1,
            "batch_id": 2,
            "quantity": 0,
            "transportation_time_days": 1.0,
        },
        headers=net_headers,
    )
    assert bad_qty.status_code == 422

    # Invalid transfer: source == destination
    same_fac = client.post(
        "/api/transfers",
        json={
            "source_facility_id": 1,
            "destination_facility_id": 1,
            "medicine_id": 1,
            "batch_id": 1,
            "quantity": 1,
            "transportation_time_days": 1.0,
        },
        headers=net_headers,
    )
    assert same_fac.status_code == 400

    # Test consumption FEFO batch deduction & inventory update reconciliation
    invs = client.get("/api/inventory?facility_id=3&medicine_id=1", headers=net_headers).json()
    assert len(invs) == 1
    inv_id = invs[0]["id"]
    orig_avail = invs[0]["available_quantity"]

    cons = client.post(
        "/api/inventory/consumption",
        json={
            "facility_id": 3,
            "medicine_id": 1,
            "consumption_date": "2026-12-05",
            "quantity_consumed": 2,
        },
        headers=net_headers,
    )
    assert cons.status_code == 201
    updated = client.get("/api/inventory?facility_id=3&medicine_id=1", headers=net_headers).json()[0]
    assert updated["available_quantity"] == orig_avail - 2

    # Restore via inventory PUT and verify available_quantity reconciles
    put_res = client.put(f"/api/inventory/{inv_id}", json={"total_quantity": orig_avail}, headers=net_headers)
    assert put_res.status_code == 200
    assert put_res.json()["available_quantity"] == orig_avail


def test_health_and_prediction_model_comparison(client: TestClient):
    h_ok = client.get("/health")
    assert h_ok.status_code == 200
    assert h_ok.json()["status"] == "healthy"

    # Simulate DB connection failure on /health
    def broken_db():
        class BrokenSession:
            def execute(self, *_args, **_kwargs):
                raise RuntimeError("Simulated DB outage")
        yield BrokenSession()

    prev = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = broken_db
    h_fail = client.get("/health")
    assert h_fail.status_code == 503
    app.dependency_overrides[get_db] = prev

    # Prediction model comparison endpoint
    net_headers = _login(client, "network@zeroout.ai", "TestDemoPassword!26")
    preds = client.get("/api/predictions", headers=net_headers).json()
    assert len(preds) > 0
    comp = client.get(f"/api/predictions/{preds[0]['id']}/compare", headers=net_headers)
    assert comp.status_code == 200
    assert "selected_model" in comp.json()
    assert "models" in comp.json()


def test_medicine_y_no_donor_procurement_and_po_lifecycle(client: TestClient):
    net_headers = _login(client, "network@zeroout.ai", "TestDemoPassword!26")
    proc_headers = _login(client, "procurement@zeroout.ai", "TestDemoPassword!26")

    # Medicine Y (id=2) has no safe donor surplus -> redistribution returns 0 proposals for MED-Y
    redist_y = client.post("/api/redistribution/analyze", json={"medicine_id": 2}, headers=net_headers)
    assert redist_y.status_code == 200
    assert len(redist_y.json()) == 0

    # Procurement analysis recommends purchasing MED-Y for Facility A (id=1)
    proc_y = client.post(
        "/api/procurement/analyze",
        json={"facility_id": 1, "medicine_id": 2, "planning_period_days": 30},
        headers=proc_headers,
    )
    assert proc_y.status_code == 200
    recs = proc_y.json()
    assert len(recs) == 1
    rec = recs[0]
    assert rec["recommended_quantity"] > 0

    # Approve procurement recommendation & create PO
    app_rec = client.post(f"/api/procurement/recommendations/{rec['id']}/approve", headers=proc_headers)
    assert app_rec.status_code == 200
    assert app_rec.json()["status"] == "approved"

    po_res = client.post(
        "/api/purchase-orders",
        json={
            "facility_id": 1,
            "supplier_id": 1,
            "medicine_id": 2,
            "quantity": rec["recommended_quantity"],
        },
        headers=proc_headers,
    )
    assert po_res.status_code == 201
    po_id = po_res.json()["id"]

    recv_po = client.post(f"/api/purchase-orders/{po_id}/receive", headers=proc_headers)
    assert recv_po.status_code == 200
    assert recv_po.json()["status"] == "received"


def test_root_favicon_docs_and_spa_routes(client: TestClient):
    root = client.get("/")
    assert root.status_code == 200

    fav = client.get("/favicon.ico")
    assert fav.status_code in (200, 204)

    docs = client.get("/docs")
    assert docs.status_code == 200

    unknown_api = client.get("/api/nonexistent-endpoint")
    assert unknown_api.status_code == 404


def test_crud_alerts_csv_export_and_demo_reset(client: TestClient):
    admin_headers = _login(client, "sysadmin@zeroout.ai", "TestDemoPassword!26")

    # Create & delete facility
    fac_res = client.post(
        "/api/facilities",
        json={
            "facility_name": "Test Regional Clinic",
            "facility_code": "FAC-TEST",
            "facility_type": "Clinic",
            "address": "123 Health Ave",
            "latitude": 12.95,
            "longitude": 77.60,
            "minimum_storage_capacity": 1500,
        },
        headers=admin_headers,
    )
    assert fac_res.status_code == 201
    fac_id = fac_res.json()["id"]
    assert client.delete(f"/api/facilities/{fac_id}", headers=admin_headers).status_code == 204

    # Resolve an alert
    alerts = client.get("/api/alerts", headers=admin_headers).json()
    if alerts:
        res_alert = client.post(f"/api/alerts/{alerts[0]['id']}/resolve", headers=admin_headers)
        assert res_alert.status_code == 200
        assert res_alert.json()["is_resolved"] is True

    # CSV export
    csv_res = client.get("/api/reports/export", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]

    # Demo reset re-seeds & warms predictions
    reset_res = client.post("/api/admin/reset-demo", headers=admin_headers)
    assert reset_res.status_code == 200
    assert len(client.get("/api/predictions", headers=admin_headers).json()) > 0
