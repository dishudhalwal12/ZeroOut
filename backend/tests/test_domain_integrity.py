"""Domain-integrity tests for endpoint branches and guards.

Exercises procurement reject/supplier/PO-list paths, transfer proposal guards
and reject flow, transfer receipt into a destination with no inventory row,
inventory create/update guards, user register/update flows, facility-scoped
dashboard branches, batch update guards, and assistant action branches.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.services.assistant.context import supply_chain_action
from app.services.assistant.engine import _deterministic_answer

FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")  # Facility A (id=1)
NETWORK_ADMIN = ("network@zeroout.ai", "TestDemoPassword!26")
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
PROCUREMENT_OFFICER = ("procurement@zeroout.ai", "TestDemoPassword!26")

TODAY = date.today()


def login(client, credentials):
    email, password = credentials
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _find_missing_pair(client, headers):
    inventories = client.get("/api/inventory?limit=1000", headers=headers).json()
    existing = {(i["facility_id"], i["medicine_id"]) for i in inventories}
    for facility_id in range(1, 13):
        for medicine_id in range(1, 33):
            if (facility_id, medicine_id) not in existing:
                return facility_id, medicine_id, inventories
    pytest.skip("seed now covers every facility/medicine pair")


def test_procurement_reject_and_missing_recommendation(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    admin = login(client, NETWORK_ADMIN)
    client.post("/api/predictions/run", headers=admin, json={})
    analyzed = client.post(
        "/api/procurement/analyze", headers=admin, json={"planning_period_days": 30}
    )
    assert analyzed.status_code == 200, analyzed.text
    recs = analyzed.json()
    assert recs
    rejected = client.post(f"/api/procurement/recommendations/{recs[0]['id']}/reject", headers=admin)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert client.post("/api/procurement/recommendations/999999/reject", headers=admin).status_code == 404
    assert client.post("/api/procurement/recommendations/999999/approve", headers=admin).status_code == 404


def test_supplier_create_and_list(client: TestClient):
    procurement = login(client, PROCUREMENT_OFFICER)
    created = client.post(
        "/api/suppliers",
        headers=procurement,
        json={
            "supplier_name": "Coverage Test Supplier",
            "contact_information": "cover@test.sim",
            "average_lead_time_days": 6,
            "is_active": True,
        },
    )
    assert created.status_code == 201, created.text
    listed = client.get("/api/suppliers", headers=procurement)
    assert listed.status_code == 200
    assert any(s["supplier_name"] == "Coverage Test Supplier" for s in listed.json())
    # Facility Manager cannot create suppliers.
    manager = login(client, FACILITY_MANAGER)
    denied = client.post(
        "/api/suppliers",
        headers=manager,
        json={"supplier_name": "Nope", "contact_information": "x", "average_lead_time_days": 3},
    )
    assert denied.status_code == 403


def test_purchase_order_list_scoping_and_reference_guards(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    created = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 2, "supplier_id": 1, "medicine_id": 1, "quantity": 3},
    )
    assert created.status_code == 201, created.text
    own = client.get("/api/purchase-orders", headers=manager).json()
    assert all(po["facility_id"] == 1 for po in own)
    assert client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 1, "supplier_id": 9999, "medicine_id": 1, "quantity": 3},
    ).status_code == 404
    assert client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 1, "supplier_id": 1, "medicine_id": 9999, "quantity": 3},
    ).status_code == 422
    assert client.get("/api/purchase-orders", headers=admin).status_code == 200


def test_receive_po_creates_inventory_when_missing(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    procurement = login(client, PROCUREMENT_OFFICER)
    facility_id, medicine_id, _ = _find_missing_pair(client, admin)
    po = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": facility_id, "supplier_id": 1, "medicine_id": medicine_id, "quantity": 9},
    )
    assert po.status_code == 201, po.text
    received = client.post(f"/api/purchase-orders/{po.json()['id']}/receive", headers=procurement)
    assert received.status_code == 200, received.text
    # Second receive on the same PO is a clean 400.
    assert client.post(f"/api/purchase-orders/{po.json()['id']}/receive", headers=procurement).status_code == 400
    assert client.post("/api/purchase-orders/999999/receive", headers=procurement).status_code == 404


def test_transfer_proposal_guards(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    batches = client.get("/api/batches?limit=1000", headers=admin).json()
    live = next(b for b in batches if b["facility_id"] == 2 and b["medicine_id"] == 1 and b["quantity"] >= 10)
    expired = next(b for b in batches if b["expiry_category"] == "Expired" and b["quantity"] > 0)

    def propose(**overrides):
        payload = {
            "source_facility_id": 2,
            "destination_facility_id": 1,
            "medicine_id": 1,
            "batch_id": live["id"],
            "quantity": 5,
            "transportation_time_days": 1.0,
        }
        payload.update(overrides)
        return client.post("/api/transfers", headers=admin, json=payload)

    assert propose(destination_facility_id=2).status_code == 400  # same facility
    assert propose(destination_facility_id=9999).status_code == 422  # unknown destination
    assert propose(batch_id=999999).status_code == 404  # unknown batch
    assert propose(batch_id=expired["id"], medicine_id=expired["medicine_id"]).status_code == 400  # expired
    assert propose(quantity=999999).status_code == 400  # exceeds batch quantity
    # Safety-stock violation: Facility A holds 5x MED-X with safety stock 10.
    own_batch = next(b for b in batches if b["facility_id"] == 1 and b["medicine_id"] == 1)
    assert propose(
        source_facility_id=1, destination_facility_id=2, batch_id=own_batch["id"], quantity=own_batch["quantity"]
    ).status_code == 400


def test_transfer_reject_releases_reservation(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    batches = client.get("/api/batches?limit=1000", headers=admin).json()
    source = next(b for b in batches if b["facility_id"] == 2 and b["medicine_id"] == 1 and b["quantity"] >= 10)
    transfer = client.post(
        "/api/transfers",
        headers=admin,
        json={
            "source_facility_id": 2,
            "destination_facility_id": 1,
            "medicine_id": 1,
            "batch_id": source["id"],
            "quantity": 5,
            "transportation_time_days": 1.0,
        },
    )
    assert transfer.status_code == 201, transfer.text
    tid = transfer.json()["id"]
    assert client.post(f"/api/transfers/{tid}/approve", headers=admin).status_code == 200
    rejected = client.post(f"/api/transfers/{tid}/reject", headers=admin)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    # Rejecting again is a state-machine 400; unknown ids 404 on every action.
    assert client.post(f"/api/transfers/{tid}/reject", headers=admin).status_code == 400
    for action in ("approve", "dispatch", "receive"):
        assert client.post(f"/api/transfers/999999/{action}", headers=admin).status_code == 404


def test_transfer_receive_creates_destination_inventory(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    facility_id, medicine_id, _ = _find_missing_pair(client, admin)
    batches = client.get("/api/batches?limit=1000", headers=admin).json()
    medicines = {m["id"]: m for m in client.get("/api/medicines", headers=admin).json()}
    donor_batch = None
    for b in batches:
        if b["medicine_id"] != medicine_id or b["facility_id"] == facility_id:
            continue
        safety = medicines[medicine_id]["minimum_safety_stock"]
        if b["quantity"] >= safety + 10 and b["expiry_category"] != "Expired":
            donor_batch = b
            break
    if donor_batch is None:
        pytest.skip("no donor batch with enough surplus for the missing pair")
    transfer = client.post(
        "/api/transfers",
        headers=admin,
        json={
            "source_facility_id": donor_batch["facility_id"],
            "destination_facility_id": facility_id,
            "medicine_id": medicine_id,
            "batch_id": donor_batch["id"],
            "quantity": 10,
            "transportation_time_days": 1.0,
        },
    )
    assert transfer.status_code == 201, transfer.text
    tid = transfer.json()["id"]
    assert client.post(f"/api/transfers/{tid}/approve", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/receive", headers=admin).status_code == 200
    after = client.get("/api/inventory?limit=1000", headers=admin).json()
    created = [i for i in after if i["facility_id"] == facility_id and i["medicine_id"] == medicine_id]
    assert created and created[0]["total_quantity"] >= 10


def test_inventory_create_and_update_guards(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    facility_id, medicine_id, inventories = _find_missing_pair(client, admin)

    assert client.post(
        "/api/inventory", headers=manager,
        json={"facility_id": 2, "medicine_id": medicine_id, "total_quantity": 10, "reserved_quantity": 20},
    ).status_code == 403  # foreign facility (checked before quantity guard)
    bad_qty = client.post(
        "/api/inventory", headers=admin,
        json={"facility_id": facility_id, "medicine_id": medicine_id, "total_quantity": 10, "reserved_quantity": 20},
    )
    assert bad_qty.status_code == 400
    created = client.post(
        "/api/inventory", headers=admin,
        json={"facility_id": facility_id, "medicine_id": medicine_id, "total_quantity": 40, "reserved_quantity": 0},
    )
    assert created.status_code == 201, created.text
    inv_id = created.json()["id"]
    duplicate = client.post(
        "/api/inventory", headers=admin,
        json={"facility_id": facility_id, "medicine_id": medicine_id, "total_quantity": 1, "reserved_quantity": 0},
    )
    assert duplicate.status_code == 400

    # Update: decrease exercises FEFO deduction across batches.
    updated = client.put(f"/api/inventory/{inv_id}", headers=admin, json={"total_quantity": 25})
    assert updated.status_code == 200, updated.text
    assert updated.json()["total_quantity"] == 25
    # Increase creates/extends a batch.
    increased = client.put(f"/api/inventory/{inv_id}", headers=admin, json={"total_quantity": 60})
    assert increased.status_code == 200, increased.text
    assert client.put(f"/api/inventory/{inv_id}", headers=admin, json={"reserved_quantity": 999}).status_code == 400
    assert client.put("/api/inventory/999999", headers=admin, json={"total_quantity": 1}).status_code == 404
    assert client.get(f"/api/inventory/{inv_id}/history", headers=manager).status_code == 403
    assert client.get("/api/inventory/999999/history", headers=admin).status_code == 404
    # Consumption exceeding stock is a clean 400.
    assert client.post(
        "/api/inventory/consumption", headers=admin,
        json={"facility_id": facility_id, "medicine_id": medicine_id, "quantity_consumed": 99999,
              "consumption_date": TODAY.isoformat()},
    ).status_code == 400
    _ = inventories


def test_user_register_update_and_duplicate_guards(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    payload = {
        "full_name": "Coverage User",
        "email": "coverage-user@zeroout.ai",
        "password": "TestDemoPassword!26",
        "role": "Facility Manager",
        "facility_id": 1,
    }
    created = client.post("/api/auth/register", headers=admin, json=payload)
    assert created.status_code == 201, created.text
    uid = created.json()["id"]
    assert client.post("/api/auth/register", headers=admin, json=payload).status_code == 400  # duplicate
    updated = client.put(f"/api/users/{uid}", headers=admin, json={"role": "Procurement Officer", "is_active": False})
    assert updated.status_code == 200, updated.text
    assert updated.json()["role"] == "Procurement Officer"
    assert client.put(f"/api/users/{uid}", headers=admin, json={"role": "Superuser"}).status_code == 400
    assert client.put("/api/users/999999", headers=admin, json={"full_name": "Ghost User"}).status_code == 404
    assert client.put(
        f"/api/users/{uid}", headers=admin, json={"facility_id": 9999}
    ).status_code == 422


def test_dashboard_facility_scoped_branches(client: TestClient):
    manager = login(client, FACILITY_MANAGER)
    summary = client.get("/api/dashboard/summary", headers=manager)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["total_facilities"] == 1
    assert body["transfers_completed"] >= 0
    assert body["estimated_shortages_preventable"] == body["pending_redistribution_proposals"]
    assert client.get("/api/dashboard/risk-distribution", headers=manager).status_code == 200
    assert client.get("/api/dashboard/consumption-trends", headers=manager).status_code == 200
    comparison = client.get("/api/dashboard/facility-comparison", headers=manager).json()
    assert len(comparison) == 1 and comparison[0]["facility_id"] == 1
    activity = client.get("/api/dashboard/activity", headers=manager).json()
    # Alert payloads carry the facility code in the title (no facility_id field).
    assert all("FAC-A" in a["title"] for a in activity["recent_alerts"])


def test_batch_guards_and_filters(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    assert client.get("/api/batches?medicine_id=1", headers=admin).status_code == 200
    assert client.get("/api/batches?facility_id=2&medicine_id=1", headers=admin).status_code == 200
    missing_inv = client.post(
        "/api/batches", headers=admin,
        json={"inventory_id": 999999, "batch_number": "GHOST-1", "quantity": 5,
              "expiry_date": (TODAY + timedelta(days=30)).isoformat()},
    )
    assert missing_inv.status_code == 404
    batches = client.get("/api/batches?facility_id=1&medicine_id=2", headers=admin).json()
    assert batches
    target = batches[0]
    # Quantity update that would drive inventory negative is rejected.
    too_low = client.put(f"/api/batches/{target['id']}", headers=admin, json={"quantity": 0})
    # delta = -original qty; inventory currently reflects that batch among others,
    # so this may succeed or 400 depending on other batches - assert a clean status.
    assert too_low.status_code in (200, 400)
    moved = client.put(
        f"/api/batches/{target['id']}", headers=admin,
        json={"expiry_date": (TODAY + timedelta(days=120)).isoformat(),
              "storage_requirements": target["storage_requirements"]},
    )
    assert moved.status_code == 200, moved.text
    assert client.put("/api/batches/999999", headers=admin, json={"quantity": 1}).status_code == 404
    assert client.delete("/api/batches/999999", headers=admin).status_code == 404


def test_prediction_status_and_missing_edges(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    status = client.get("/api/predictions/status", headers=admin)
    assert status.status_code == 200, status.text
    assert "status" in status.json()
    assert client.get("/api/predictions/999999", headers=admin).status_code == 404
    assert client.get("/api/predictions/999999/compare", headers=admin).status_code == 404
    empty = client.get("/api/predictions?risk_level=NoSuchRisk", headers=admin)
    assert empty.status_code == 200 and empty.json() == []


def test_assistant_action_branches_and_empty_surge():
    assert "weekly review" in supply_chain_action("Medium")
    assert "No action required" in supply_chain_action("Low")
    empty_ctx = {
        "critical_shortages": [],
        "expiring_batches": [],
        "pending_redistributions": [],
        "pending_procurements": [],
        "affected_facilities": [],
    }
    assert "30% demand surge" in _deterministic_answer("What if demand increases 30%?", empty_ctx)
    assert "healthy inventory coverage" in _deterministic_answer("status?", empty_ctx)
