"""Atomic approve -> linked PurchaseOrder -> receive chain (Phase A)."""

from fastapi.testclient import TestClient

PROCUREMENT = ("procurement@zeroout.ai", "TestDemoPassword!26")


def _headers(client: TestClient) -> dict:
    resp = client.post(
        "/api/auth/login",
        json={"email": PROCUREMENT[0], "password": PROCUREMENT[1]},
        headers={"X-Token-Response": "bearer"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_approve_creates_linked_po_dedupes_and_receipt_increases_stock(client: TestClient):
    headers = _headers(client)

    analyzed = client.post("/api/procurement/analyze", headers=headers, json={})
    assert analyzed.status_code == 200, analyzed.text
    pending = [r for r in analyzed.json() if r["status"] == "pending"]
    assert pending, "expected at least one pending procurement recommendation"
    rec = pending[0]

    approved = client.post(f"/api/procurement/recommendations/{rec['id']}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    po_id = body["purchase_order_id"]
    assert isinstance(po_id, int)

    pos = client.get("/api/purchase-orders?limit=1000", headers=headers).json()
    linked = [po for po in pos if po["id"] == po_id]
    assert len(linked) == 1
    po = linked[0]
    assert po["recommendation_id"] == rec["id"]
    assert po["status"] == "confirmed"
    assert po["quantity"] == rec["recommended_quantity"]
    assert po["estimated_cost"] is not None and po["estimated_cost"] >= 0

    # Re-analysis must not create a duplicate pending rec for the approved pair.
    again = client.post("/api/procurement/analyze", headers=headers, json={})
    assert again.status_code == 200, again.text
    recs = client.get("/api/procurement/recommendations?limit=1000", headers=headers).json()
    duplicates = [
        r
        for r in recs
        if r["facility_id"] == rec["facility_id"]
        and r["medicine_id"] == rec["medicine_id"]
        and r["status"] == "pending"
    ]
    assert duplicates == []

    inv_before = client.get(
        f"/api/inventory?facility_id={rec['facility_id']}&limit=1000", headers=headers
    ).json()
    row_before = next(i for i in inv_before if i["medicine_id"] == rec["medicine_id"])

    received = client.post(f"/api/purchase-orders/{po_id}/receive", headers=headers)
    assert received.status_code == 200, received.text

    inv_after = client.get(
        f"/api/inventory?facility_id={rec['facility_id']}&limit=1000", headers=headers
    ).json()
    row_after = next(i for i in inv_after if i["medicine_id"] == rec["medicine_id"])
    assert row_after["total_quantity"] == row_before["total_quantity"] + po["quantity"]

    batches = client.get(
        f"/api/batches?facility_id={rec['facility_id']}&medicine_id={rec['medicine_id']}&limit=1000",
        headers=headers,
    ).json()
    received_batches = [b for b in batches if b["batch_number"].startswith(f"PO-{po_id}-")]
    assert len(received_batches) == 1
    assert received_batches[0]["quantity"] == po["quantity"]
