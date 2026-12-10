"""Security regression tests: object-level authorization and fail-closed scoping.

Covers object-level authorization (BOLA) denials, fail-closed scoping for
facility-less managers, mocked Gemini HTTP success/failure, day-0 incoming
stock credit, expiry-safe transfer batch merging, expiry-cache invalidation,
worker error sanitization, and production secret validation.
"""

import os
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.algorithms.stockout import IncomingStock, project_stockout_date
from app.core.config import get_settings
from app.main import validate_production_secret
from app.services import intelligence_service
from app.services.assistant import engine as assistant_engine
from app.services.prediction_worker import PredictionBackgroundWorker

FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")  # Facility A (id=1)
NETWORK_ADMIN = ("network@zeroout.ai", "TestDemoPassword!26")
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")
PROCUREMENT_OFFICER = ("procurement@zeroout.ai", "TestDemoPassword!26")

REF = date(2026, 1, 15)


def login(client, credentials):
    email, password = credentials
    response = client.post("/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _run_predictions(client, headers):
    # Unified job API: inline (synchronous) execution is the VERCEL=1 path.
    previous = os.environ.get("VERCEL")
    os.environ["VERCEL"] = "1"
    try:
        response = client.post("/api/predictions/run", headers=headers, json={})
    finally:
        if previous is None:
            os.environ.pop("VERCEL", None)
        else:
            os.environ["VERCEL"] = previous
    assert response.status_code == 200, response.text


def test_fm_cannot_resolve_other_facility_alert(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    _run_predictions(client, admin)
    alerts = client.get("/api/alerts?limit=1000", headers=admin).json()
    foreign = next(a for a in alerts if a["facility_id"] == 2)
    assert client.post(f"/api/alerts/{foreign['id']}/resolve", headers=manager).status_code == 403
    # Unknown alert ids are a clean 404, never a null-body 500.
    assert client.post("/api/alerts/999999/resolve", headers=admin).status_code == 404


def test_fm_alert_listing_is_facility_scoped(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    _run_predictions(client, admin)
    own = client.get("/api/alerts", headers=manager).json()
    assert all(a["facility_id"] == 1 for a in own)


def test_fm_cannot_receive_other_facility_purchase_order(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    procurement = login(client, PROCUREMENT_OFFICER)
    po = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 2, "supplier_id": 1, "medicine_id": 1, "quantity": 5},
    )
    assert po.status_code == 201, po.text
    po_id = po.json()["id"]
    assert client.post(f"/api/purchase-orders/{po_id}/receive", headers=manager).status_code == 403
    assert client.post(f"/api/purchase-orders/{po_id}/receive", headers=procurement).status_code == 200


def test_po_create_rejects_unknown_references(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    response = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 9999, "supplier_id": 1, "medicine_id": 1, "quantity": 5},
    )
    assert response.status_code == 422


def test_fm_cannot_read_other_facility_prediction_by_id(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    manager = login(client, FACILITY_MANAGER)
    _run_predictions(client, admin)
    preds = client.get("/api/predictions?limit=500", headers=admin).json()
    foreign = next(p for p in preds if p["facility_id"] == 2)
    own = next(p for p in preds if p["facility_id"] == 1)
    assert client.get(f"/api/predictions/{foreign['id']}", headers=manager).status_code == 403
    assert client.get(f"/api/predictions/{foreign['id']}/compare", headers=manager).status_code == 403
    assert client.get(f"/api/predictions/{own['id']}", headers=manager).status_code == 200


def test_fm_cannot_trigger_network_redistribution_analysis(client: TestClient):
    manager = login(client, FACILITY_MANAGER)
    admin = login(client, NETWORK_ADMIN)
    assert client.post("/api/redistribution/analyze", headers=manager, json={}).status_code == 403
    assert client.post("/api/redistribution/analyze", headers=admin, json={}).status_code == 200


def test_fm_cannot_read_global_audit_logs(client: TestClient):
    manager = login(client, FACILITY_MANAGER)
    admin = login(client, NETWORK_ADMIN)
    assert client.get("/api/audit-logs", headers=manager).status_code == 403
    assert client.get("/api/audit-logs", headers=admin).status_code == 200


def test_transfer_dispatch_receive_facility_guards(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    manager = login(client, FACILITY_MANAGER)  # Facility A
    batches = client.get("/api/batches?limit=1000", headers=admin).json()
    source_batch = next(
        b for b in batches if b["facility_id"] == 2 and b["medicine_id"] == 1 and b["quantity"] >= 10
    )
    transfer = client.post(
        "/api/transfers",
        headers=admin,
        json={
            "source_facility_id": 2,
            "destination_facility_id": 3,
            "medicine_id": 1,
            "batch_id": source_batch["id"],
            "quantity": 5,
            "transportation_time_days": 1.0,
        },
    )
    assert transfer.status_code == 201, transfer.text
    tid = transfer.json()["id"]
    # Facility A manager is neither the source (B) nor the destination (C).
    assert client.post(f"/api/transfers/{tid}/approve", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=manager).status_code == 403
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/receive", headers=manager).status_code == 403
    assert client.post(f"/api/transfers/{tid}/receive", headers=admin).status_code == 200


def test_facility_less_manager_fails_closed(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    created = client.post(
        "/api/auth/register",
        headers=admin,
        json={
            "full_name": "No Facility Manager",
            "email": "nofacility@zeroout.ai",
            "password": "TestDemoPassword!26",
            "role": "Facility Manager",
            "facility_id": None,
        },
    )
    assert created.status_code == 201, created.text
    orphan = login(client, ("nofacility@zeroout.ai", "TestDemoPassword!26"))
    # API-created users must rotate their initial password before any access.
    changed = client.post(
        "/api/auth/change-password",
        headers=orphan,
        json={"current_password": "TestDemoPassword!26", "new_password": "OrphanNewPass!26"},
    )
    assert changed.status_code == 200, changed.text
    # Scoped reads fail closed with 403 instead of leaking network data...
    assert client.get("/api/dashboard/summary", headers=orphan).status_code == 403
    # ...and facility listing returns an empty result.
    assert client.get("/api/facilities", headers=orphan).json() == []


def test_register_rejects_unknown_facility(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    response = client.post(
        "/api/auth/register",
        headers=admin,
        json={
            "full_name": "Bad Facility User",
            "email": "badfac@zeroout.ai",
            "password": "TestDemoPassword!26",
            "role": "Facility Manager",
            "facility_id": 9999,
        },
    )
    assert response.status_code == 422


class _FakeGeminiResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": "Grounded Gemini answer"}]}}]}


class _FakeGeminiClient:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        assert headers and headers.get("x-goog-api-key") == "test-key-123"
        assert "key=" not in url  # key must travel in the header, never the URL
        return _FakeGeminiResponse()


class _FailingGeminiClient:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        raise httpx.ConnectError("network down", request=httpx.Request("POST", url))


def test_gemini_mocked_success_via_header_key(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", "test-key-123")
    monkeypatch.setattr(assistant_engine.httpx, "Client", _FakeGeminiClient)
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat", headers=headers, json={"question": "Which medicines are at risk and why?"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "Grounded Gemini answer"
    assert body["provider"].startswith("Gemini")


def test_gemini_http_failure_falls_back_deterministically(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", "test-key-123")
    monkeypatch.setattr(assistant_engine.httpx, "Client", _FailingGeminiClient)
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat", headers=headers, json={"question": "Which medicines are at risk and why?"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["provider"] == "Deterministic Supply-Chain Engine"


def test_assistant_evidence_is_facility_scoped_and_named(client: TestClient):
    manager = login(client, FACILITY_MANAGER)
    response = client.post(
        "/api/assistant/chat",
        headers=manager,
        json={"question": "What should we procure?", "facility_id": 1},
    )
    assert response.status_code == 200, response.text
    data = response.json()["supporting_data"]
    for proc in data["pending_procurements"]:
        assert proc["facility_id"] == 1
        assert proc["facility_name"]
        assert proc["medicine_name"]
    for redist in data["pending_redistributions"]:
        assert 1 in (redist["facility_id"], redist.get("source_facility_id"))
        assert redist["facility_name"]
        assert redist["medicine_name"]


def test_day0_incoming_po_is_credited_in_projection():
    # 5 on hand, 5/day demand, +10 arriving today -> zero at day 3 (not day 1).
    result = project_stockout_date(
        usable_stock=5,
        average_daily_demand=5.0,
        ref_date=REF,
        incoming_orders=[IncomingStock(delivery_date=REF, quantity=10)],
    )
    assert result == REF + timedelta(days=3)


def test_transfer_receive_with_mismatched_expiry_creates_separate_batch(client: TestClient):
    admin = login(client, NETWORK_ADMIN)
    batches = client.get("/api/batches?limit=1000", headers=admin).json()
    source = next(b for b in batches if b["facility_id"] == 2 and b["medicine_id"] == 1 and b["quantity"] >= 10)
    inventories = client.get("/api/inventory?limit=1000", headers=admin).json()
    dest_inv = next(i for i in inventories if i["facility_id"] == 1 and i["medicine_id"] == 1)
    # Pre-seed a same-number batch at the destination with a far-future expiry.
    seeded = client.post(
        "/api/batches",
        headers=admin,
        json={
            "inventory_id": dest_inv["id"],
            "batch_number": source["batch_number"],
            "quantity": 7,
            "manufacturing_date": (date.today() - timedelta(days=30)).isoformat(),
            "expiry_date": (date.today() + timedelta(days=900)).isoformat(),
            "storage_requirements": source["storage_requirements"],
        },
    )
    assert seeded.status_code == 201, seeded.text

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
    assert client.post(f"/api/transfers/{tid}/dispatch", headers=admin).status_code == 200
    assert client.post(f"/api/transfers/{tid}/receive", headers=admin).status_code == 200

    after = client.get("/api/batches?limit=1000", headers=admin).json()
    same_number = [b for b in after if b["facility_id"] == 1 and b["batch_number"] == source["batch_number"]]
    assert len(same_number) == 2
    quantities = {b["quantity"] for b in same_number}
    assert quantities == {7, 5}  # received units did NOT merge into the 900-day batch


def test_worker_status_never_leaks_exception_detail():
    worker = PredictionBackgroundWorker()

    def failing_runner(_db):
        raise RuntimeError("postgresql://zeroout:supersecret@db.internal/zeroout")

    class _Session:
        def close(self):
            pass

    started = worker.trigger(
        session_factory=lambda: _Session(),
        runner=failing_runner,
        max_retries=0,
        retry_delay_seconds=0.01,
    )
    assert started is True
    assert worker.wait(timeout=3.0) is True
    status = worker.get_status()
    assert status["last_error"] == "Prediction warmup failed; see server logs"
    assert "supersecret" not in status["last_error"]
    assert "postgresql" not in status["last_error"]


def test_production_secret_validation_fails_fast():
    weak_values = [
        "dev-insecure-secret-key-change-in-production-32chars",  # dev default
        "replace-with-a-strong-random-secret-key-min-32-chars",  # legacy .env.example placeholder
        "REPLACE_WITH_32_CHAR_RANDOM_SECRET",  # current .env.example placeholder
        "changeme-changeme-changeme-changeme12",
        "your-secret-key-here-your-secret-key",
        "placeholder-placeholder-placeholder12",
        "example-key-example-key-example-key1",
        "too-short",
        "x" * 48,  # long enough but trivially low entropy (<10 distinct chars)
    ]
    for value in weak_values:
        cfg = SimpleNamespace(ENVIRONMENT="production", SECRET_KEY=value)
        try:
            validate_production_secret(cfg)
            raise AssertionError(f"expected RuntimeError for weak secret: {value!r}")
        except RuntimeError:
            pass

    strong = SimpleNamespace(
        ENVIRONMENT="production", SECRET_KEY="K7$vQ9!mZ2#xL8&pR4@wT6^nB3*Yd5%hN9_q"
    )
    validate_production_secret(strong)  # must not raise
    dev_env = SimpleNamespace(
        ENVIRONMENT="development", SECRET_KEY="dev-local-secret-key-0123456789abcdef-XYZ"
    )
    validate_production_secret(dev_env)  # >= 32 chars passes outside production
    # Short secrets are rejected in ALL environments.
    short_dev = SimpleNamespace(ENVIRONMENT="development", SECRET_KEY="short")
    try:
        validate_production_secret(short_dev)
        raise AssertionError("expected RuntimeError for short dev secret")
    except RuntimeError:
        pass


def test_expiry_cache_invalidated_by_po_receive_and_prediction_run(client: TestClient):
    admin = login(client, SYSTEM_ADMIN)
    procurement = login(client, PROCUREMENT_OFFICER)

    before = client.get("/api/expiry/overview?facility_id=2", headers=admin).json()["total_batches"]
    po = client.post(
        "/api/purchase-orders",
        headers=admin,
        json={"facility_id": 2, "supplier_id": 1, "medicine_id": 1, "quantity": 5},
    )
    assert po.status_code == 201, po.text
    assert client.post(f"/api/purchase-orders/{po.json()['id']}/receive", headers=procurement).status_code == 200
    after = client.get("/api/expiry/overview?facility_id=2", headers=admin).json()["total_batches"]
    assert after == before + 1

    # Re-prime the cache, then a prediction run must drop it (demand inputs changed).
    client.get("/api/expiry/overview?facility_id=2", headers=admin)
    assert intelligence_service._expiry_overview_cache
    _run_predictions(client, admin)
    assert intelligence_service._expiry_overview_cache == {}


def test_predictions_get_is_bounded_and_scoped(client: TestClient):
    manager = login(client, FACILITY_MANAGER)
    response = client.get("/api/predictions?limit=5", headers=manager)
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) <= 5
    assert all(r["facility_id"] == 1 for r in rows)
    assert client.get("/api/predictions?limit=99999", headers=manager).status_code == 422
