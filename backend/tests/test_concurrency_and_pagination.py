"""Concurrency, state-guard and pagination regressions.

Covers transit+buffer/storage enforcement on direct transfer creation and
dispatch, procurement 409 state guards, consumption validation, scoped
prediction-status counts, production docs gating, expiry demand_source
transparency, and assistant grounding (deterministic accuracy + Gemini guard).
"""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import _is_production, app
from app.services.assistant import engine as assistant_engine

FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")  # Facility A (id=1)
NETWORK_ADMIN = ("network@zeroout.ai", "TestDemoPassword!26")
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
TODAY = date.today()


def login(client, credentials):
    email, password = credentials
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _inventory(client, headers, facility_id, medicine_id):
    rows = client.get(
        f"/api/inventory?limit=1000&facility_id={facility_id}&medicine_id={medicine_id}",
        headers=headers,
    ).json()
    assert rows, (facility_id, medicine_id)
    return rows[0]


def _make_batch(client, headers, inventory_id, batch_number, quantity, expiry_days, storage):
    response = client.post(
        "/api/batches",
        headers=headers,
        json={
            "inventory_id": inventory_id,
            "batch_number": batch_number,
            "quantity": quantity,
            "manufacturing_date": (TODAY - timedelta(days=30)).isoformat(),
            "expiry_date": (TODAY + timedelta(days=expiry_days)).isoformat(),
            "storage_requirements": storage,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _transfer_payload(batch, quantity=5, transport=1.0):
    return {
        "source_facility_id": 2,
        "destination_facility_id": 1,
        "medicine_id": 1,
        "batch_id": batch["id"],
        "quantity": quantity,
        "transportation_time_days": transport,
    }


def test_transfer_creation_rejects_batch_expiring_inside_transit_buffer(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    inv = _inventory(client, admin, 2, 1)
    batch = _make_batch(client, admin, inv["id"], "TEST-SOON-001", 50, 3, "Room Temperature (15-25C)")
    # 5 days transit + 7-day buffer = 12 days needed; batch lives only 3.
    response = client.post("/api/transfers", headers=admin, json=_transfer_payload(batch, transport=5.0))
    assert response.status_code == 400, response.text
    assert "buffer" in response.json()["detail"]


def test_transfer_creation_rejects_storage_mismatch(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    inv = _inventory(client, admin, 2, 1)
    batch = _make_batch(client, admin, inv["id"], "TEST-STOR-001", 50, 180, "Cold Chain (2-8C)")
    response = client.post("/api/transfers", headers=admin, json=_transfer_payload(batch))
    assert response.status_code == 400, response.text
    assert "storage" in response.json()["detail"].lower()


def test_transfer_dispatch_revalidates_expiry_window(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    inv = _inventory(client, admin, 2, 1)
    batch = _make_batch(client, admin, inv["id"], "TEST-DISP-001", 50, 180, "Room Temperature (15-25C)")
    created = client.post("/api/transfers", headers=admin, json=_transfer_payload(batch))
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    assert client.post(f"/api/transfers/{tid}/approve", headers=admin).status_code == 200
    shortened = client.put(
        f"/api/batches/{batch['id']}",
        headers=admin,
        json={"expiry_date": (TODAY + timedelta(days=2)).isoformat()},
    )
    assert shortened.status_code == 200, shortened.text
    response = client.post(f"/api/transfers/{tid}/dispatch", headers=admin)
    assert response.status_code == 400, response.text
    assert "buffer" in response.json()["detail"]


def test_transfer_transportation_time_bounded(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    inv = _inventory(client, admin, 2, 1)
    batch = _make_batch(client, admin, inv["id"], "TEST-BOUND-01", 50, 180, "Room Temperature (15-25C)")
    response = client.post(
        "/api/transfers", headers=admin, json=_transfer_payload(batch, transport=45.0)
    )
    assert response.status_code == 422, response.text


def test_procurement_approve_reject_state_guards(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    analyzed = client.post(
        "/api/procurement/analyze",
        headers=admin,
        json={"facility_id": 1, "medicine_id": 2, "planning_period_days": 30},
    )
    assert analyzed.status_code == 200, analyzed.text
    recs = analyzed.json()
    assert recs, "Medicine Y at Facility A must produce a procurement recommendation"
    rec_id = recs[0]["id"]
    approved = client.post(f"/api/procurement/recommendations/{rec_id}/approve", headers=admin)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert client.post(f"/api/procurement/recommendations/{rec_id}/approve", headers=admin).status_code == 409
    assert client.post(f"/api/procurement/recommendations/{rec_id}/reject", headers=admin).status_code == 409


def test_consumption_rejects_zero_quantity_and_missing_inventory(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    zero = client.post(
        "/api/inventory/consumption",
        headers=admin,
        json={
            "facility_id": 1,
            "medicine_id": 1,
            "consumption_date": TODAY.isoformat(),
            "quantity_consumed": 0,
        },
    )
    assert zero.status_code == 422, zero.text

    inventories = client.get("/api/inventory?limit=1000", headers=admin).json()
    pairs = {(row["facility_id"], row["medicine_id"]) for row in inventories}
    facilities = client.get("/api/facilities", headers=admin).json()
    medicines = client.get("/api/medicines", headers=admin).json()
    missing = next(
        (f["id"], m["id"])
        for f in facilities
        for m in medicines
        if (f["id"], m["id"]) not in pairs
    )
    response = client.post(
        "/api/inventory/consumption",
        headers=admin,
        json={
            "facility_id": missing[0],
            "medicine_id": missing[1],
            "consumption_date": TODAY.isoformat(),
            "quantity_consumed": 1,
        },
    )
    assert response.status_code == 404, response.text


def test_prediction_status_count_is_facility_scoped(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    admin = login(client, SYSTEM_ADMIN)
    run = client.post("/api/predictions/run", headers=admin, json={})
    assert run.status_code == 200, run.text
    manager = login(client, FACILITY_MANAGER)
    scoped = client.get("/api/predictions/status", headers=manager)
    assert scoped.status_code == 200, scoped.text
    network_total = client.get("/api/predictions/status", headers=admin).json()["persisted_predictions"]
    own = scoped.json()["persisted_predictions"]
    all_preds = client.get("/api/predictions?limit=1000", headers=admin).json()
    expected_own = len([p for p in all_preds if p["facility_id"] == 1])
    assert own == expected_own
    assert own < network_total


def test_production_disables_interactive_docs():
    assert _is_production("production") is True
    assert _is_production("development") is False
    # The test environment is not production, so docs remain available locally.
    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"


def test_expiry_rows_carry_prediction_demand_source(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    admin = login(client, SYSTEM_ADMIN)
    assert client.post("/api/predictions/run", headers=admin, json={}).status_code == 200
    rows = client.get("/api/expiry/at-risk", headers=admin).json()
    assert rows
    assert all(row["demand_source"] == "prediction" for row in rows)


def test_expiry_no_history_is_explicit_for_unpredicted_pair(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    facility = client.post(
        "/api/facilities",
        headers=admin,
        json={
            "facility_name": "Surgical Patch Test Facility",
            "facility_code": "FAC-TEST-FB",
            "facility_type": "Test Clinic",
            "address": "1 Test Way",
            "latitude": 12.97,
            "longitude": 77.59,
        },
    )
    assert facility.status_code == 201, facility.text
    medicine = client.post(
        "/api/medicines",
        headers=admin,
        json={
            "medicine_name": "Surgical Patch Test Medicine",
            "generic_name": "Test Generic",
            "medicine_code": "TEST-FB-001",
            "category": "Test",
            "unit": "vial",
            "criticality": "Essential",
            "minimum_safety_stock": 10,
            "unit_price": 10.0,
            "storage_requirements": "Room Temperature (15-25C)",
        },
    )
    assert medicine.status_code == 201, medicine.text
    inventory = client.post(
        "/api/inventory",
        headers=admin,
        json={
            "facility_id": facility.json()["id"],
            "medicine_id": medicine.json()["id"],
            "total_quantity": 0,
            "reserved_quantity": 0,
        },
    )
    assert inventory.status_code == 201, inventory.text
    _make_batch(client, admin, inventory.json()["id"], "TEST-FB-B01", 100, 10, "Room Temperature (15-25C)")
    rows = client.get(f"/api/expiry/at-risk?facility_id={facility.json()['id']}", headers=admin).json()
    assert rows
    assert all(row["demand_source"] == "no_history" for row in rows)


def test_expiry_uses_consumption_history_mean_when_no_prediction(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    facility = client.post("/api/facilities", headers=admin, json={
        "facility_name": "History Demand Facility", "facility_code": "FAC-TEST-HIST",
        "facility_type": "Test Clinic", "address": "2 Test Way",
        "latitude": 12.97, "longitude": 77.59,
    })
    assert facility.status_code == 201, facility.text
    medicine = client.post("/api/medicines", headers=admin, json={
        "medicine_name": "History Demand Medicine", "generic_name": "Test Generic",
        "medicine_code": "TEST-HIST-001", "category": "Test", "unit": "vial",
        "criticality": "Essential", "minimum_safety_stock": 10, "unit_price": 10.0,
        "storage_requirements": "Room Temperature (15-25C)",
    })
    assert medicine.status_code == 201, medicine.text
    inventory = client.post("/api/inventory", headers=admin, json={
        "facility_id": facility.json()["id"], "medicine_id": medicine.json()["id"],
        "total_quantity": 100, "reserved_quantity": 0,
    })
    assert inventory.status_code == 201, inventory.text
    for qty, days_ago in ((4, 2), (6, 1)):
        cons = client.post("/api/inventory/consumption", headers=admin, json={
            "facility_id": facility.json()["id"], "medicine_id": medicine.json()["id"],
            "consumption_date": (TODAY - timedelta(days=days_ago)).isoformat(),
            "quantity_consumed": qty,
        })
        assert cons.status_code in (200, 201), cons.text
    _make_batch(client, admin, inventory.json()["id"], "TEST-HIST-B01", 100, 10, "Room Temperature (15-25C)")
    rows = client.get(f"/api/expiry/at-risk?facility_id={facility.json()['id']}", headers=admin).json()
    assert rows
    assert all(row["demand_source"] == "consumption_history" for row in rows)
    assert all(row["expected_consumed_before_expiry"] == 50 for row in rows)  # mean 5/day x 10d


def test_assistant_expiry_answer_uses_stored_action_and_rationale(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=admin,
        json={"question": "Which medicines are approaching expiry?"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    batch = body["supporting_data"]["expiring_batches"][0]
    assert batch["recommended_action"] in body["answer"]
    assert batch["action_rationale"][:40] in body["answer"]


def test_assistant_surge_answer_uses_projection_from_context(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=admin,
        json={"question": "What happens if medicine consumption increases by 30%?"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    top = body["supporting_data"]["critical_shortages"][0]
    surge_dos = top["surge_30"]["days_of_stock"]
    assert f"~{surge_dos} days of stock" in body["answer"]
    assert top["usable_stock"] >= 0
    assert "incoming_orders" in top


class _FakeGeminiResponse:
    def __init__(self, text):
        self._text = text

    def raise_for_status(self):
        pass

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._text}]}}]}


def _fake_gemini_client_class(text):
    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json=None, headers=None):
            return _FakeGeminiResponse(text)

    return _FakeClient


def test_gemini_ungrounded_number_falls_back_to_deterministic(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", "test-key-123")
    monkeypatch.setattr(
        assistant_engine.httpx, "Client", _fake_gemini_client_class("Transfer 9999 units tomorrow")
    )
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=headers,
        json={"question": "Which medicines are at risk and why?"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "Deterministic Supply-Chain Engine"
    assert "9999" not in body["answer"]


def test_gemini_empty_answer_falls_back_to_deterministic(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", "test-key-123")
    monkeypatch.setattr(assistant_engine.httpx, "Client", _fake_gemini_client_class("  "))
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=headers,
        json={"question": "Which medicines are at risk and why?"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["provider"] == "Deterministic Supply-Chain Engine"


def _function_section(source: str, name: str) -> str:
    start = source.index(f"def {name}(")
    following = source.find("\ndef ", start + 1)
    return source[start:] if following == -1 else source[start:following]


def test_stock_mutation_paths_apply_row_locks_in_deterministic_order():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    transfer_src = (root / "app" / "services" / "transfer_service.py").read_text()
    approve = _function_section(transfer_src, "approve_transfer")
    reject = _function_section(transfer_src, "reject_transfer")
    dispatch = _function_section(transfer_src, "dispatch_transfer")
    receive = _function_section(transfer_src, "receive_transfer")
    for section in (approve, reject, dispatch):
        assert ".with_for_update()" in section
        assert "order_by(Inventory.id.asc())" in section
    for section in (approve, dispatch):
        assert "order_by(MedicineBatch.id.asc())" in section
        assert ".with_for_update()" in section
    # Receive locks Transfer first, then Inventory, then MedicineBatch via helpers.
    lock_inv = _function_section(transfer_src, "_lock_destination_inventory")
    credit_batch = _function_section(transfer_src, "_credit_destination_batch")
    assert "order_by(Inventory.id.asc())" in lock_inv
    assert "order_by(MedicineBatch.id.asc())" in credit_batch
    assert ".with_for_update()" in lock_inv
    assert ".with_for_update()" in credit_batch
    assert receive.index("_lock_destination_inventory(db, transfer)") < receive.index("_credit_destination_batch(")
    # Transfer row is always locked first in every mutation path.
    for section in (approve, reject, dispatch):
        assert section.index(".with_for_update()") < section.index("order_by(Inventory.id.asc())")
    assert receive.index(".with_for_update()") < receive.index("_lock_destination_inventory(db, transfer)")

    procurement_src = (root / "app" / "services" / "procurement_commands.py").read_text()
    po_receive = _function_section(procurement_src, "receive_purchase_order")
    assert "order_by(Inventory.id.asc())" in po_receive
    assert "order_by(MedicineBatch.id.asc())" in po_receive
    assert po_receive.count(".with_for_update()") >= 3


def test_sequential_double_dispatch_and_receive_preserve_stock_invariants(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    source_inv = _inventory(client, admin, 2, 1)
    batch = _make_batch(client, admin, source_inv["id"], "TEST-LOCK-001", 50, 180, "Room Temperature (15-25C)")
    source_before = _inventory(client, admin, 2, 1)["total_quantity"]
    dest_before = _inventory(client, admin, 1, 1)["total_quantity"]

    created = client.post("/api/transfers", headers=admin, json=_transfer_payload(batch, quantity=5))
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    assert client.post(f"/api/transfers/{tid}/approve", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=admin).status_code == 200
    # Second dispatch must be rejected without moving stock again.
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=admin).status_code == 400
    assert client.post(f"/api/transfers/{tid}/receive", headers=admin).status_code == 200
    # Second receive must be rejected without crediting stock again.
    assert client.post(f"/api/transfers/{tid}/receive", headers=admin).status_code == 400

    assert _inventory(client, admin, 2, 1)["total_quantity"] == source_before - 5
    assert _inventory(client, admin, 1, 1)["total_quantity"] == dest_before + 5
    batches = client.get("/api/batches?limit=1000&facility_id=2&medicine_id=1", headers=admin).json()
    moved = next(b for b in batches if b["batch_number"] == "TEST-LOCK-001")
    assert moved["quantity"] == 45


def test_po_receive_applies_exactly_once(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    suppliers = client.get("/api/suppliers", headers=admin).json()
    assert suppliers
    created = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 1, "medicine_id": 1, "supplier_id": suppliers[0]["id"], "quantity": 7},
    )
    assert created.status_code == 201, created.text
    po_id = created.json()["id"]
    before = _inventory(client, admin, 1, 1)["total_quantity"]
    assert client.post(f"/api/purchase-orders/{po_id}/receive", headers=admin).status_code == 200
    assert client.post(f"/api/purchase-orders/{po_id}/receive", headers=admin).status_code == 400
    assert _inventory(client, admin, 1, 1)["total_quantity"] == before + 7


def test_bounded_pagination_on_collection_endpoints(client: TestClient, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    admin = login(client, SYSTEM_ADMIN)
    assert client.post("/api/predictions/run", headers=admin, json={}).status_code == 200
    collections = [
        "/api/suppliers",
        "/api/purchase-orders",
        "/api/users",
        "/api/medicines",
        "/api/facilities",
        "/api/predictions",
    ]
    for path in collections:
        total = client.get(f"{path}?limit=1000&offset=0", headers=admin).json()
        first = client.get(f"{path}?limit=2&offset=0", headers=admin).json()
        second = client.get(f"{path}?limit=2&offset=2", headers=admin).json()
        assert len(first) == min(2, len(total)), path
        assert len(first) + len(second) <= len(total), path
        first_ids = {row["id"] for row in first}
        second_ids = {row["id"] for row in second}
        assert first_ids.isdisjoint(second_ids), path
        assert client.get(f"{path}?limit=0", headers=admin).status_code == 422, path
