"""Smart redistribution: constrained FEFO/CBC allocation of surplus stock.

Pure decision logic (no DB, no HTTP): donor batch options and receiver
needs are matched only when storage is compatible (``can_store``), the
batch survives transit plus the usage buffer, and the donor keeps its
safety stock. The CBC mixed-integer program in ``_solver`` minimises
unmet demand and transport cost (with an expiry-urgency bonus); any
solver failure falls back to the deterministic FEFO-then-distance
allocator so a valid plan is always produced.
"""

from __future__ import annotations

import math
from datetime import date

from app.algorithms._plan_types import (
    AllocationTuple,
    DonorBatchOption,
    EdgeTuple,
    OptimizedTransferPlan,
    ReceiverNeed,
)
from app.algorithms._solver import MAX_SOLVER_EDGES as MAX_SOLVER_EDGES
from app.algorithms._solver import SOLVER_TIME_LIMIT_MS as SOLVER_TIME_LIMIT_MS
from app.algorithms._solver import _ortools_allocate as _ortools_allocate_impl

# Kill-switch for the OR-Tools path (callers may disable the solver to force the FEFO
# fallback); the wrapper below reads the module global at call time.
ORTOOLS_AVAILABLE = True

__all__ = [
    "MAX_SOLVER_EDGES",
    "SOLVER_TIME_LIMIT_MS",
    "AllocationTuple",
    "DonorBatchOption",
    "EdgeTuple",
    "OptimizedTransferPlan",
    "ReceiverNeed",
    "_greedy_fefo_allocate",
    "_ortools_allocate",
    "can_store",
    "estimate_transport_days",
    "haversine_km",
    "optimize_redistribution",
]


def can_store(medicine_storage: str, facility_storage: str) -> bool:
    """Storage compatibility matrix (replaces exact-string equality).

    Cold-Chain/Refrigerated medicines require a Cold-Chain facility;
    Protected-from-Light medicines require Protected/Controlled/Cold-Chain;
    Room-Temperature medicines are accepted by all standard/controlled
    (and cold-chain) depots. Unknown requirements fall back to exact
    normalized equality.
    """
    med = (medicine_storage or "").strip().lower()
    fac = (facility_storage or "").strip().lower()
    has_cold = "cold" in fac or "refriger" in fac
    has_protected = "protected" in fac or "controlled" in fac or has_cold
    if "cold" in med or "refriger" in med:
        return has_cold
    if "protected from light" in med or "protected-from-light" in med:
        return has_protected
    if "room temperature" in med or "controlled" in med:
        return bool(fac)
    return med == fac


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two lat/lon points, rounded to 2dp."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


# Base dispatch allowance plus transit at a regional-courier pace.
TRANSIT_BASE_DAYS = 0.25
TRANSIT_SPEED_KM_PER_DAY = 300.0


def estimate_transport_days(distance_km: float) -> float:
    """Transit estimate: base allowance plus distance at TRANSIT_SPEED_KM_PER_DAY."""
    return max(TRANSIT_BASE_DAYS, round(TRANSIT_BASE_DAYS + (distance_km / TRANSIT_SPEED_KM_PER_DAY), 2))


def _ortools_allocate(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    edges: list[EdgeTuple],
    weight_transport_cost: float,
    weight_unmet_demand: float,
    weight_expiry_saving: float,
) -> tuple[list[AllocationTuple], bool]:
    """Delegate to the CBC solver, passing the module kill-switch flag."""
    return _ortools_allocate_impl(
        donors,
        receivers,
        edges,
        weight_transport_cost,
        weight_unmet_demand,
        weight_expiry_saving,
        ortools_available=ORTOOLS_AVAILABLE,
    )


def _greedy_fefo_allocate(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    edges: list[EdgeTuple],
) -> list[AllocationTuple]:
    """Deterministic FEFO-then-distance fallback plan (no solver required)."""
    rem_fac_surplus: dict[int, int] = {}
    for d in donors:
        current = rem_fac_surplus.get(d.facility_id, d.eligible_surplus)
        rem_fac_surplus[d.facility_id] = min(current, d.eligible_surplus)
    rem_batch_qty = {i: d.batch_quantity for i, d in enumerate(donors)}
    rem_req = {i: r.requirement_qty for i, r in enumerate(receivers)}

    allocations: list[AllocationTuple] = []
    for d_idx, r_idx, dist_km, transport_days, _ in sorted(edges, key=lambda e: (e[4], e[2])):
        fac_id = donors[d_idx].facility_id
        qty = min(rem_fac_surplus[fac_id], rem_batch_qty[d_idx], rem_req[r_idx])
        if qty > 0:
            allocations.append((d_idx, r_idx, qty, dist_km, transport_days))
            rem_fac_surplus[fac_id] -= qty
            rem_batch_qty[d_idx] -= qty
            rem_req[r_idx] -= qty
    return allocations


def _eligible_edges(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    ref_date: date,
    min_usage_buffer_days: int,
) -> list[EdgeTuple]:
    """Feasible donor->receiver edges: storage-compatible, unexpired past transit+buffer."""
    edges: list[EdgeTuple] = []
    for d_idx, d in enumerate(donors):
        if d.eligible_surplus <= 0 or d.batch_quantity <= 0:
            continue
        days_to_expiry = (d.batch_expiry_date - ref_date).days
        if days_to_expiry <= 0:
            continue  # Never distribute expired medicines
        for r_idx, r in enumerate(receivers):
            if d.facility_id == r.facility_id or r.requirement_qty <= 0:
                continue
            if not can_store(d.storage_requirements, r.storage_requirements):
                continue
            dist_km = haversine_km(d.latitude, d.longitude, r.latitude, r.longitude)
            transport_days = estimate_transport_days(dist_km)
            # Ensure medicine remains valid for expected transport + usage period
            if days_to_expiry <= math.ceil(transport_days) + min_usage_buffer_days:
                continue
            edges.append((d_idx, r_idx, dist_km, transport_days, days_to_expiry))
    return edges


def optimize_redistribution(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    ref_date: date,
    weight_transport_cost: float = 1.0,
    weight_unmet_demand: float = 10.0,
    weight_expiry_saving: float = 3.0,
    min_usage_buffer_days: int = 7,
    max_edges: int = MAX_SOLVER_EDGES,
) -> list[OptimizedTransferPlan]:
    """
    Optimize multi-donor, multi-receiver medicine redistribution using Google OR-Tools MIP.
    Objective:
      Minimize:
        w_unmet * sum(unmet_r)
        + w_transport * sum(distance_norm_{d,r} * x_{d,r})
        - w_expiry * sum(expiry_urgency_d * x_{d,r})
    Constraints:
      1. Donor cannot transfer more than its eligible_surplus (stock - safety_stock)
      2. Donor cannot transfer more than the specific batch's available quantity
      3. Receiver receives at most its requirement_qty
      4. Batch must not be expired and must remain valid for transport + min_usage_buffer_days
      5. Storage requirements must be compatible
    """
    if not donors or not receivers:
        return []
    edges = _eligible_edges(donors, receivers, ref_date, min_usage_buffer_days)

    if not edges:
        return []

    if len(edges) > max_edges:
        # Oversized instance: skip the solver, fall back cleanly to FEFO.
        allocations = _greedy_fefo_allocate(donors, receivers, edges)
        solver_failed = True
        return _build_plans(
            allocations, donors, receivers, ref_date, min_usage_buffer_days
        )

    allocations, solver_failed = _ortools_allocate(
        donors,
        receivers,
        edges,
        weight_transport_cost,
        weight_unmet_demand,
        weight_expiry_saving,
    )

    # Deterministic fallback when OR-Tools is unavailable, cannot start, or the
    # solver returns INFEASIBLE / non-optimal status.
    if not allocations and (solver_failed or not ORTOOLS_AVAILABLE):
        allocations = _greedy_fefo_allocate(donors, receivers, edges)

    return _build_plans(allocations, donors, receivers, ref_date, min_usage_buffer_days)


def _build_plans(
    allocations: list[AllocationTuple],
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    ref_date: date,
    min_usage_buffer_days: int,
) -> list[OptimizedTransferPlan]:
    # Build rich proposal objects
    """
    Materialize allocations into OptimizedTransferPlan rows.

    Running donor/receiver stock is decremented/incremented per allocation so
    before-after figures stay consistent when a facility appears in several
    plans; expiry_validation records remaining days vs transit + buffer.
    """
    donor_running_stock = {d.facility_id: d.total_usable_stock for d in donors}
    receiver_running_stock = {r.facility_id: r.usable_stock for r in receivers}
    plans: list[OptimizedTransferPlan] = []

    for d_idx, r_idx, qty, dist_km, transport_days in allocations:
        d = donors[d_idx]
        r = receivers[r_idx]

        d_before = donor_running_stock[d.facility_id]
        d_after = d_before - qty
        donor_running_stock[d.facility_id] = d_after

        r_before = receiver_running_stock[r.facility_id]
        r_after = r_before + qty
        receiver_running_stock[r.facility_id] = r_after

        days_to_exp = (d.batch_expiry_date - ref_date).days
        added_days = round(qty / max(0.5, r.daily_demand), 1)
        priority = "critical" if r.usable_stock <= r.safety_stock * 0.5 else "high"

        plans.append(
            OptimizedTransferPlan(
                source_facility_id=d.facility_id,
                source_facility_name=d.facility_name,
                destination_facility_id=r.facility_id,
                destination_facility_name=r.facility_name,
                batch_id=d.batch_id,
                batch_number=d.batch_number,
                batch_expiry_date=d.batch_expiry_date,
                recommended_quantity=qty,
                distance_km=dist_km,
                estimated_transport_days=transport_days,
                donor_stock_before=d_before,
                donor_stock_after=d_after,
                donor_safety_stock=d.safety_stock,
                receiver_stock_before=r_before,
                receiver_stock_after=r_after,
                expiry_validation=(
                    f"Valid ({days_to_exp}d remaining; exceeds {transport_days}d transit "
                    f"+ {min_usage_buffer_days}d buffer)"
                ),
                expected_benefit=(
                    f"Extends receiver coverage by +{added_days} days; "
                    f"preserves donor safety stock ({d_after} >= {d.safety_stock})"
                ),
                validation_status="Validated",
                reason=(
                    f"{r.facility_name} faces shortage ({r.usable_stock} units, {r.daily_demand:.1f}/day); "
                    f"{d.facility_name} holds {d.eligible_surplus} surplus units above safety stock."
                ),
                priority=priority,
            )
        )

    return plans
