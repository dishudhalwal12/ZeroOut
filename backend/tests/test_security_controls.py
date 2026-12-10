"""Security-control regression tests.

Covers the hardening added in this release: security headers, CSP, SPA path
traversal, facility-scoped transfer authorization, safe error responses, rate
limiting, grounded assistant evidence, and expiry action exposure.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from app import main as main_module
from app.core.security import limiter
from app.database.session import get_db
from app.main import app

FACILITY_MANAGER = ("manager.a@zeroout.ai", "TestDemoPassword!26")
NETWORK_ADMIN = ("network@zeroout.ai", "TestDemoPassword!26")
SYSTEM_ADMIN = ("sysadmin@zeroout.ai", "TestDemoPassword!26")


def login(client, credentials):
    email, password = credentials
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}, headers={"X-Token-Response": "bearer"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
}


def test_security_headers_present_on_api_responses(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    for header, expected in SECURITY_HEADERS.items():
        assert response.headers.get(header) == expected
    assert "permissions-policy" in response.headers
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_security_headers_present_on_error_responses(client: TestClient):
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 401
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"


def test_csp_is_not_applied_to_openapi_docs(client: TestClient):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


def test_hsts_only_in_production(client: TestClient, monkeypatch):
    assert "strict-transport-security" not in client.get("/health").headers
    monkeypatch.setattr(main_module.settings, "ENVIRONMENT", "production")
    response = client.get("/health")
    assert response.headers["strict-transport-security"].startswith("max-age=31536000")


def test_spa_candidate_rejects_traversal(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>shell</html>")
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")

    monkeypatch.setattr(main_module, "FRONTEND_DIST", dist)
    assert main_module.resolve_static_candidate("index.html") == (dist / "index.html").resolve()
    assert main_module.resolve_static_candidate("../secret.txt") is None
    assert main_module.resolve_static_candidate("nested/../../secret.txt") is None
    assert main_module.resolve_static_candidate("") is None


def test_spa_does_not_serve_files_outside_dist(client: TestClient, tmp_path, monkeypatch):
    dist = tmp_path / "public"
    dist.mkdir()
    (dist / "index.html").write_text("<html>app-shell</html>")
    (tmp_path / "private.txt").write_text("TOP-SECRET")

    monkeypatch.setattr(main_module, "FRONTEND_DIST", dist)
    monkeypatch.setattr(main_module, "_HAS_FRONTEND", True)

    for path in ("/../private.txt", "/%2e%2e%2fprivate.txt", "/nested/../../private.txt"):
        response = client.get(path)
        assert "TOP-SECRET" not in response.text


def test_health_error_is_sanitized(client: TestClient):
    original = app.dependency_overrides.get(get_db)

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError(
                "connection failed: postgresql://zeroout:supersecret@db.internal/zeroout"
            )

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        response = client.get("/health")
    finally:
        if original is not None:
            app.dependency_overrides[get_db] = original
        else:
            app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "database": "error"}
    assert "supersecret" not in response.text
    assert "postgresql" not in response.text


def test_cross_facility_transfer_is_forbidden(client: TestClient):
    manager_headers = login(client, FACILITY_MANAGER)
    admin_headers = login(client, NETWORK_ADMIN)

    batches = client.get("/api/batches?limit=1000", headers=admin_headers).json()
    foreign = next(b for b in batches if b["facility_id"] != 1)

    response = client.post(
        "/api/transfers",
        headers=manager_headers,
        json={
            "source_facility_id": foreign["facility_id"],
            "destination_facility_id": 1,
            "medicine_id": foreign["medicine_id"],
            "batch_id": foreign["id"],
            "quantity": 1,
            "transportation_time_days": 1.0,
        },
    )
    assert response.status_code == 403
    assert "denied" in response.json()["detail"].lower()


def test_transfer_requires_authentication(client: TestClient):
    client.cookies.clear()
    response = client.post("/api/transfers", json={})
    assert response.status_code == 401


def test_rate_limiter_registry_covers_sensitive_routes():
    registered = {
        route: [str(entry.limit) for entry in entries]
        for route, entries in limiter._route_limits.items()
    }
    assert registered["app.api.auth.login"] == ["15 per 1 minute"]
    assert registered["app.api.assistant.chat_assistant"] == ["20 per 1 minute"]
    assert registered["app.api.reports.reset_demo_data"] == ["3 per 1 minute"]
    assert registered["app.api.predictions.trigger_predictions"] == ["10 per 1 minute"]
    assert registered["app.api.redistribution.run_redistribution_analysis"] == ["5 per 1 minute"]
    assert registered["app.api.procurement.run_procurement_analysis"] == ["10 per 1 minute"]
    assert registered["app.api.simulation.simulate_scenario"] == ["10 per 1 minute"]


def test_login_rate_limit_returns_429(client: TestClient, rate_limiter_enabled):
    statuses = []
    for _ in range(16):
        statuses.append(
            client.post(
                "/api/auth/login",
                json={"email": "nobody@zeroout.ai", "password": "wrong-password"},
            headers={"X-Token-Response": "bearer"}).status_code
        )
    assert 429 in statuses
    assert statuses.count(401) == 15


def test_expiry_at_risk_exposes_recommended_action(client: TestClient):
    headers = login(client, NETWORK_ADMIN)
    response = client.get("/api/expiry/at-risk", headers=headers)
    assert response.status_code == 200
    rows = response.json()
    assert rows, "seeded dataset must contain at-risk batches"

    allowed = {
        "DISPOSE_EXPIRED",
        "URGENT_REDISTRIBUTE",
        "PRIORITIZE_FEFO_DISPENSE",
        "REDUCE_REORDER_AND_MONITOR",
        "SAFE_HOLD",
    }
    for row in rows:
        assert row["recommended_action"] in allowed
        assert row["action_rationale"]

    overview = client.get("/api/expiry/overview", headers=headers).json()
    assert overview["total_batches"] >= len(rows)
    assert set(overview["counts"]) == {"Expired", "Critical", "Approaching Expiry", "Safe"}
    assert "recommended_action" in overview["at_risk_batches"][0]


def test_assistant_returns_grounded_decision_evidence(client: TestClient):
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=headers,
        json={"question": "Which medicines are at risk and why?"},
    )
    assert response.status_code == 200
    body = response.json()
    data = body["supporting_data"]
    assert isinstance(data["affected_facilities"], list)
    assert body["provider"]

    for shortage in data["critical_shortages"]:
        assert shortage["contributing_factors"]
        assert shortage["recommended_action"]
        assert shortage["facility_name"]
        assert shortage["medicine_name"]


def test_assistant_deterministic_fallback_explains_why(client: TestClient):
    # No GEMINI_API_KEY is configured in the repository, so the deterministic
    # grounded fallback is always the provider under test.
    headers = login(client, NETWORK_ADMIN)
    response = client.post(
        "/api/assistant/chat",
        headers=headers,
        json={"question": "What is the stockout risk right now?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "Deterministic Supply-Chain Engine"
    assert "**Why:**" in body["answer"]
    assert "Recommended action" in body["answer"]


def test_assistant_rejects_invalid_question(client: TestClient):
    headers = login(client, NETWORK_ADMIN)
    response = client.post("/api/assistant/chat", headers=headers, json={"question": "x"})
    assert response.status_code == 422


def test_admin_reset_requires_system_admin(client: TestClient):
    network_headers = login(client, NETWORK_ADMIN)
    admin_headers = login(client, SYSTEM_ADMIN)

    assert client.post("/api/admin/reset-demo", headers=network_headers).status_code == 403
    assert client.post("/api/admin/reset-demo", headers=admin_headers).status_code == 200


def test_repository_ships_no_secrets_or_databases():
    """The repository must never ship a real .env or SQLite database."""
    repo_root = Path(__file__).resolve().parents[2]
    forbidden = {".env", "zeroout.db", "zeroout.db-wal", "zeroout.db-shm"}
    present = {child.name for child in repo_root.iterdir() if child.name in forbidden}
    assert present == set(), f"forbidden files present in repo root: {present}"


def test_oversized_request_body_rejected_with_413(client: TestClient):
    response = client.post(
        "/api/auth/login",
        content=b"x" * 1_100_000,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["detail"] == "Request body too large"


def test_small_request_body_passes_size_guard(client: TestClient):
    response = client.post(
        "/api/auth/login",
        json={"email": "nobody@zeroout.ai", "password": "whatever-password"},
    )
    assert response.status_code == 401
