"""Assistant intent branches + admin CRUD coverage."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services.assistant.engine import _deterministic_answer

NETWORK = ("network@zeroout.ai", "TestDemoPassword!26")
ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")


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


CTX = {
    "critical_shortages": [
        {
            "facility": 1,
            "facility_name": "Facility A",
            "medicine_name": "Medicine X",
            "daily_demand": 4.0,
            "days_of_stock": 1.25,
            "risk_level": "Critical",
            "stockout_date": "2026-12-11",
            "contributing_factors": "Usable stock (5) is at or below safety stock (10)",
            "recommended_action": "Trigger emergency redistribution.",
        }
    ],
    "affected_facilities": ["Facility A"],
    "expiring_batches": [
        {
            "batch_number": "B01",
            "facility_name": "Facility B",
            "medicine_name": "Medicine Y",
            "quantity": 40,
            "days_remaining": 9,
            "quantity_at_risk": 25,
            "recommended_action": "URGENT_REDISTRIBUTE",
            "action_rationale": "25 of 40 units expire in 9 days.",
        }
    ],
    "pending_redistributions": [
        {"quantity": 33, "priority": "critical", "explanation": "Facility A is short."}
    ],
    "pending_procurements": [
        {
            "facility_id": 1,
            "medicine_id": 1,
            "quantity": 120,
            "estimated_cost": 2400.0,
            "explanation": "30-day demand plus safety stock.",
        }
    ],
}

EMPTY_CTX = {
    "critical_shortages": [],
    "affected_facilities": [],
    "expiring_batches": [],
    "pending_redistributions": [],
    "pending_procurements": [],
}


def test_deterministic_answer_expiry_branch():
    answer = _deterministic_answer("Which medicines are approaching expiry?", CTX)
    assert "Approaching Expiry" in answer
    assert "URGENT_REDISTRIBUTE" in answer  # stored computed action, not a generic sentence
    assert "units expire in 9 days" in answer  # stored rationale is rendered verbatim
    assert "25 units at risk" in answer


def test_deterministic_answer_redistribution_branch():
    answer = _deterministic_answer("Which facilities have transferable surplus?", CTX)
    assert "Prioritized Redistribution" in answer
    assert "33 units" in answer
    assert "human approval" in answer


def test_deterministic_answer_procurement_branch():
    answer = _deterministic_answer("What should we purchase this month?", CTX)
    assert "Recommended Procurement Actions" in answer
    assert "120 units" in answer


def test_deterministic_answer_surge_branch():
    answer = _deterministic_answer("What happens if consumption increases by 30%?", CTX)
    assert "30% Demand Surge" in answer
    assert "5.2" in answer  # 4.0 * 1.3


def test_deterministic_answer_default_includes_why_and_action():
    answer = _deterministic_answer("What is the stockout situation?", CTX)
    assert "**Why:**" in answer
    assert "Recommended action" in answer
    assert "Affected facilities" in answer


def test_deterministic_answer_empty_context_is_healthy():
    assert "healthy inventory coverage" in _deterministic_answer("Any risk?", EMPTY_CTX)
    assert "No non-expired batches" in _deterministic_answer("Any expiry?", EMPTY_CTX)
    assert "No pending redistribution" in _deterministic_answer("Any surplus?", EMPTY_CTX)
    assert "No pending procurement" in _deterministic_answer("Any purchases?", EMPTY_CTX)


def test_medicine_crud_lifecycle(client: TestClient, admin_headers):
    payload = {
        "medicine_name": "Test Medicine",
        "generic_name": "Test Generic",
        "medicine_code": f"TEST-{date.today().isoformat()}",
        "category": "Analgesic",
        "unit": "Tablet",
        "criticality": "Essential",
        "minimum_safety_stock": 25,
        "unit_price": 3.5,
        "storage_requirements": "Room Temperature (15-25C)",
    }
    created = client.post("/api/medicines", headers=admin_headers, json=payload)
    assert created.status_code == 201, created.text
    medicine = created.json()

    updated = client.put(
        f"/api/medicines/{medicine['id']}",
        headers=admin_headers,
        json={"minimum_safety_stock": 40},
    )
    assert updated.status_code == 200
    assert updated.json()["minimum_safety_stock"] == 40

    deleted = client.delete(f"/api/medicines/{medicine['id']}", headers=admin_headers)
    assert deleted.status_code == 204


def test_medicine_rejects_invalid_payload(client: TestClient, admin_headers):
    response = client.post(
        "/api/medicines",
        headers=admin_headers,
        json={"medicine_name": "X", "generic_name": "", "medicine_code": ""},
    )
    assert response.status_code == 422


def test_facility_create_and_update(client: TestClient, admin_headers):
    payload = {
        "facility_name": "Test District Hospital",
        "facility_code": f"TST-{date.today().isoformat()}",
        "facility_type": "District Hospital",
        "address": "1 Test Road",
        "latitude": 12.9,
        "longitude": 77.6,
        "minimum_storage_capacity": 500,
    }
    created = client.post("/api/facilities", headers=admin_headers, json=payload)
    assert created.status_code == 201, created.text
    facility = created.json()

    fetched = client.get(f"/api/facilities/{facility['id']}", headers=admin_headers)
    assert fetched.status_code == 200

    updated = client.put(
        f"/api/facilities/{facility['id']}",
        headers=admin_headers,
        json={"minimum_storage_capacity": 750},
    )
    assert updated.status_code == 200
    assert updated.json()["minimum_storage_capacity"] == 750

    assert client.delete(f"/api/facilities/{facility['id']}", headers=admin_headers).status_code == 204


def test_inventory_reserved_quantity_update(client: TestClient, headers):
    inventories = client.get("/api/inventory?limit=1000", headers=headers).json()
    inventory = inventories[0]
    response = client.put(
        f"/api/inventory/{inventory['id']}",
        headers=headers,
        json={"reserved_quantity": 3},
    )
    assert response.status_code == 200
    assert response.json()["reserved_quantity"] == 3
