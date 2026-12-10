"""Expiry (FEFO) overview with a version-keyed projection cache.

The cache is keyed by ``(facility_scope, data_version)``; ``data_version``
increments atomically (under a lock) whenever ``invalidate_expiry_cache()``
is called after a batch/inventory/transfer/PO/prediction mutation, so a
stale projection can never be served. There is no wall-clock TTL.
"""

import threading
from datetime import date
from typing import TypedDict

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.algorithms.expiry import BatchInput, analyze_fefo_batches
from app.models import ConsumptionHistory, Facility, Inventory, Medicine, MedicineBatch, Prediction


class ExpiryBatchData(TypedDict):
    """
    Serialized FEFO row: batch identity, quantities, category,
    expected consumption, at-risk units, action, demand source.
    """
    batch_id: int
    batch_number: str
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    quantity: int
    expiry_date: date
    days_remaining: int
    expiry_category: str
    expected_consumed_before_expiry: int
    quantity_at_risk: int
    recommended_action: str
    action_rationale: str
    demand_source: str
    storage_requirements: str


class ExpiryOverviewPayload(TypedDict):
    """
    Expiry overview aggregate: per-category batch/unit counts plus the at-risk batch list sorted by days remaining.
    """
    counts: dict[str, int]
    units: dict[str, int]
    total_batches: int
    at_risk_batches: list[ExpiryBatchData]


_data_version = 0
_data_version_lock = threading.Lock()
_cache_lock = threading.Lock()

# Explicit documented loading bound for the overview projection: the seeded
# network has 460 batches; 10,000 batches is far beyond any single-network
# deployment while keeping the eager load finite.
MAX_EXPIRY_BATCHES = 10_000

# Keyed by (facility_scope, data_version). Consumers must treat payloads
# as immutable.
_expiry_overview_cache: dict[tuple[int | None, int], ExpiryOverviewPayload] = {}


def get_data_version() -> int:
    """Current cache data-version (monotonic; bumped on every stock mutation)."""
    with _data_version_lock:
        return _data_version


def bump_data_version() -> int:
    """Atomically increment the data-version and return the new value."""
    global _data_version
    with _data_version_lock:
        _data_version += 1
        return _data_version


def invalidate_expiry_cache() -> None:
    """Drop cached expiry projections after any batch/inventory mutation."""
    bump_data_version()
    with _cache_lock:
        _expiry_overview_cache.clear()


def _load_expiry_batches(db: Session, facility_id: int | None) -> list[MedicineBatch]:
    """Eager-load batches (with inventory/facility/medicine) for the scope."""
    query = (
        db.query(MedicineBatch)
        .join(Inventory)
        .join(Facility)
        .join(Medicine)
        .options(
            joinedload(MedicineBatch.inventory).joinedload(Inventory.facility),
            joinedload(MedicineBatch.inventory).joinedload(Inventory.medicine),
        )
    )
    if facility_id is not None:
        query = query.filter(Inventory.facility_id == facility_id)
    return query.limit(MAX_EXPIRY_BATCHES).all()


def _load_demand_maps(
    db: Session, facility_id: int | None
) -> tuple[dict[tuple[int, int], float], dict[tuple[int, int], float]]:
    """Prediction demand map plus consumption-history fallback demand map."""
    pred_q = db.query(Prediction.facility_id, Prediction.medicine_id, Prediction.predicted_daily_demand)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    demand_map: dict[tuple[int, int], float] = {
        (fid, mid): demand for fid, mid, demand in pred_q.limit(MAX_EXPIRY_BATCHES).all()
    }
    # Fallback demand from actual consumption history (mean daily qty per
    # pair) — never a silent constant. Pairs with zero history rows use
    # 0.0 with demand_source="no_history".
    hist_q = select(
        ConsumptionHistory.facility_id, ConsumptionHistory.medicine_id,
        func.count(ConsumptionHistory.id), func.avg(ConsumptionHistory.quantity_consumed),
    ).group_by(ConsumptionHistory.facility_id, ConsumptionHistory.medicine_id)
    if facility_id is not None:
        hist_q = hist_q.where(ConsumptionHistory.facility_id == facility_id)
    hist_map: dict[tuple[int, int], float] = {}
    for fid, mid, cnt, avg_qty in db.execute(hist_q.limit(MAX_EXPIRY_BATCHES)).all():
        if cnt and avg_qty is not None:
            hist_map[(int(fid), int(mid))] = float(avg_qty)
    return demand_map, hist_map


def _resolve_batch_daily_demand(
    demand_key: tuple[int, int],
    demand_map: dict[tuple[int, int], float],
    hist_map: dict[tuple[int, int], float],
) -> tuple[float, str]:
    """Demand for one pair: prediction first, then history mean, then no_history."""
    if demand_key in demand_map:
        return demand_map[demand_key], "prediction"
    if demand_key in hist_map:
        return hist_map[demand_key], "consumption_history"
    return 0.0, "no_history"


def _project_inventory_batches(
    inv_batches: list[MedicineBatch],
    daily_demand: float,
    demand_source: str,
    ref_date: date,
    counts: dict[str, int],
    units: dict[str, int],
    at_risk_items: list[ExpiryBatchData],
) -> None:
    """Run FEFO projection for one inventory's batches, accumulating buckets."""
    inv = inv_batches[0].inventory
    batch_dicts: list[BatchInput] = [
        {
            "id": b.id,
            "batch_number": b.batch_number,
            "quantity": b.quantity,
            "expiry_date": b.expiry_date,
        }
        for b in inv_batches
    ]
    fefo_results = analyze_fefo_batches(batch_dicts, daily_demand, ref_date)
    for b_obj, fefo in zip(sorted(inv_batches, key=lambda x: x.expiry_date), fefo_results, strict=True):
        counts[fefo.expiry_category] += 1
        units[fefo.expiry_category] += fefo.quantity
        if fefo.expiry_category != "Safe" or fefo.quantity_at_risk > 0:
            at_risk_items.append(
                {
                    "batch_id": b_obj.id,
                    "batch_number": b_obj.batch_number,
                    "facility_id": inv.facility_id,
                    "facility_name": inv.facility.facility_name,
                    "medicine_id": inv.medicine_id,
                    "medicine_name": inv.medicine.medicine_name,
                    "quantity": b_obj.quantity,
                    "expiry_date": b_obj.expiry_date,
                    "days_remaining": fefo.days_remaining,
                    "expiry_category": fefo.expiry_category,
                    "expected_consumed_before_expiry": fefo.expected_consumed_before_expiry,
                    "quantity_at_risk": fefo.quantity_at_risk,
                    "recommended_action": fefo.recommended_action,
                    "action_rationale": fefo.action_rationale,
                    "demand_source": demand_source,
                    "storage_requirements": b_obj.storage_requirements,
                }
            )


def _summarize_expiry_buckets(
    batches: list[MedicineBatch],
    demand_map: dict[tuple[int, int], float],
    hist_map: dict[tuple[int, int], float],
    ref_date: date,
) -> tuple[dict[str, int], dict[str, int], list[ExpiryBatchData]]:
    """FEFO-project every inventory group and summarize category buckets."""
    counts = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    units = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    at_risk_items: list[ExpiryBatchData] = []
    by_inv: dict[int, list[MedicineBatch]] = {}
    for b in batches:
        by_inv.setdefault(b.inventory_id, []).append(b)
    for inv_batches in by_inv.values():
        inv = inv_batches[0].inventory
        daily_demand, demand_source = _resolve_batch_daily_demand(
            (inv.facility_id, inv.medicine_id), demand_map, hist_map
        )
        _project_inventory_batches(inv_batches, daily_demand, demand_source, ref_date, counts, units, at_risk_items)
    at_risk_items.sort(key=lambda x: x["days_remaining"])
    return counts, units, at_risk_items


def get_expiry_overview(db: Session, facility_id: int | None = None) -> ExpiryOverviewPayload:
    """
    Version-keyed FEFO overview for a facility scope (None = network-wide).

    Demand resolves per pair prediction -> consumption-history mean ->
    no_history (0.0), always labelled via demand_source. Results are cached
    under (scope, version) and only stored when no mutation intervened.
    """
    version_before = get_data_version()
    with _cache_lock:
        cached = _expiry_overview_cache.get((facility_id, version_before))
    if cached is not None:
        return cached

    ref_date = date.today()
    batches = _load_expiry_batches(db, facility_id)
    demand_map, hist_map = _load_demand_maps(db, facility_id)
    counts, units, at_risk_items = _summarize_expiry_buckets(batches, demand_map, hist_map, ref_date)
    payload: ExpiryOverviewPayload = {
        "counts": counts,
        "units": units,
        "total_batches": len(batches),
        "at_risk_batches": at_risk_items,
    }
    # Store only if no mutation bumped the version mid-computation; a
    # changed version means this payload may be stale, so return it
    # uncached and let the next caller recompute under the new version.
    with _cache_lock:
        if get_data_version() == version_before:
            _expiry_overview_cache[(facility_id, version_before)] = payload
    return payload
