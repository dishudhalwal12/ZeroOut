from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Protocol, cast

# --- OR-Tools solver surface (structural protocol; ortools has no stubs) ---


class _SolverConstraint(Protocol):
    pass


class _LinearExpression(Protocol):
    """A solver variable or linear combination of variables.

    ``__eq__`` is intentionally not overridden here: OR-Tools overloads it
    at runtime to build constraints, and ``solver.Add`` accepts the result
    opaquely; typing it would clash with ``object.__eq__``.
    """

    def solution_value(self) -> float: ...
    def __add__(self, other: object) -> _LinearExpression: ...
    def __radd__(self, other: object) -> _LinearExpression: ...
    def __le__(self, other: float) -> _SolverConstraint: ...


class _SolverObjective(Protocol):
    def SetCoefficient(self, var: _LinearExpression, coefficient: float) -> None: ...
    def SetMinimization(self) -> None: ...



class _Solver(Protocol):
    def SetTimeLimit(self, milliseconds: int) -> None: ...
    def IntVar(self, lb: float, ub: float, name: str) -> _LinearExpression: ...
    def NumVar(self, lb: float, ub: float, name: str) -> _LinearExpression: ...
    def Add(self, constraint: object) -> _SolverConstraint: ...
    def Objective(self) -> _SolverObjective: ...
    def Solve(self) -> int: ...


class _SolverFactory(Protocol):
    OPTIMAL: int
    FEASIBLE: int

    @staticmethod
    def CreateSolver(name: str) -> _Solver | None: ...


class _Pywraplp(Protocol):
    Solver: _SolverFactory


# Lazy OR-Tools: the solver library is imported on first use inside
# _load_pywraplp(), not at module import, so importing the FastAPI app on a
# serverless cold start does not pay the ortools import cost. Setting
# ORTOOLS_AVAILABLE=False forces the deterministic FEFO fallback without
# ever importing ortools (used by tests).
ORTOOLS_AVAILABLE = True
_pywraplp: _Pywraplp | None = None


def _load_pywraplp() -> _Pywraplp | None:
    """Import and cache ``ortools.linear_solver.pywraplp``; None if unavailable."""
    global _pywraplp
    if _pywraplp is None:
        try:
            from ortools.linear_solver import pywraplp
        except ImportError:
            return None
        _pywraplp = cast(_Pywraplp, pywraplp)
    return _pywraplp

# Hard guards so an oversized instance can never stall a request: instances
# with more candidate edges than this skip OR-Tools entirely and use the
# deterministic FEFO allocator; the CBC solver itself is time-limited.
MAX_SOLVER_EDGES = 2000
SOLVER_TIME_LIMIT_MS = 5000

# (donor_idx, receiver_idx, distance_km, transport_days, days_to_expiry)
EdgeTuple = tuple[int, int, float, float, int]
# (donor_idx, receiver_idx, quantity, distance_km, transport_days)
AllocationTuple = tuple[int, int, int, float, float]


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
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def estimate_transport_days(distance_km: float) -> float:
    # Base dispatch + transit time (approx 300 km/day regional medical courier)
    return max(0.25, round(0.25 + (distance_km / 300.0), 2))


@dataclass
class DonorBatchOption:
    facility_id: int
    facility_name: str
    latitude: float
    longitude: float
    total_usable_stock: int
    safety_stock: int
    eligible_surplus: int
    batch_id: int
    batch_number: str
    batch_quantity: int
    batch_expiry_date: date
    storage_requirements: str


@dataclass
class ReceiverNeed:
    facility_id: int
    facility_name: str
    latitude: float
    longitude: float
    usable_stock: int
    safety_stock: int
    daily_demand: float
    requirement_qty: int
    storage_requirements: str


@dataclass
class OptimizedTransferPlan:
    source_facility_id: int
    source_facility_name: str
    destination_facility_id: int
    destination_facility_name: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    recommended_quantity: int
    distance_km: float
    estimated_transport_days: float
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int
    receiver_stock_before: int
    receiver_stock_after: int
    expiry_validation: str
    expected_benefit: str
    validation_status: str
    reason: str
    priority: str


def _ortools_allocate(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    edges: list[EdgeTuple],
    weight_transport_cost: float,
    weight_unmet_demand: float,
    weight_expiry_saving: float,
) -> tuple[list[AllocationTuple], bool]:
    """Solve the redistribution MIP with CBC.

    Returns ``(allocations, failed)``. ``failed`` is True whenever the engine is
    unavailable or the solver returns a non-optimal/non-feasible status, so the
    caller can fall back to the deterministic FEFO plan instead of silently
    returning an empty proposal list.
    """
    if not ORTOOLS_AVAILABLE:
        return [], True
    if len(edges) > MAX_SOLVER_EDGES:
        return [], True

    pywraplp = _load_pywraplp()
    if pywraplp is None:
        return [], True

    solver = pywraplp.Solver.CreateSolver("CBC")
    if solver is None:
        return [], True
    solver.SetTimeLimit(SOLVER_TIME_LIMIT_MS)

    x = {}
    for d_idx, r_idx, _dist, _transport, _days in edges:
        ub = min(
            donors[d_idx].eligible_surplus,
            donors[d_idx].batch_quantity,
            receivers[r_idx].requirement_qty,
        )
        x[(d_idx, r_idx)] = solver.IntVar(0, ub, f"x_{d_idx}_{r_idx}")

    unmet = {
        r_idx: solver.NumVar(0, receivers[r_idx].requirement_qty, f"unmet_{r_idx}")
        for r_idx in range(len(receivers))
    }

    # Index edges once so each constraint is built in O(edges), not O(F*D*E).
    edges_by_donor: dict[int, list[EdgeTuple]] = {}
    edges_by_receiver: dict[int, list[EdgeTuple]] = {}
    for edge in edges:
        edges_by_donor.setdefault(edge[0], []).append(edge)
        edges_by_receiver.setdefault(edge[1], []).append(edge)

    # Donor facility surplus constraint: the conservative (minimum) per-facility
    # eligible surplus bounds the sum of all of that facility's batch variables.
    facility_batches: dict[int, list[int]] = {}
    for d_idx, d in enumerate(donors):
        facility_batches.setdefault(d.facility_id, []).append(d_idx)

    for _fac_id, d_indices in facility_batches.items():
        fac_surplus = min(donors[di].eligible_surplus for di in d_indices)
        vars_for_fac = [
            x[(edge[0], edge[1])] for di in d_indices for edge in edges_by_donor.get(di, [])
        ]
        if vars_for_fac:
            solver.Add(sum(vars_for_fac) <= fac_surplus)

    # Individual batch capacity constraint
    for d_idx, d in enumerate(donors):
        vars_for_batch = [x[(edge[0], edge[1])] for edge in edges_by_donor.get(d_idx, [])]
        if vars_for_batch:
            solver.Add(sum(vars_for_batch) <= d.batch_quantity)

    # Receiver demand balance
    for r_idx, r in enumerate(receivers):
        vars_for_rec = [x[(edge[0], edge[1])] for edge in edges_by_receiver.get(r_idx, [])]
        # OR-Tools overloads __eq__ to build the equality constraint; calling
        # it directly avoids a static overlap check against int.
        solver.Add((sum(vars_for_rec) + unmet[r_idx]).__eq__(r.requirement_qty))

    # Objective function
    objective = solver.Objective()
    for r_idx in range(len(receivers)):
        objective.SetCoefficient(unmet[r_idx], weight_unmet_demand)

    for d_idx, r_idx, dist_km, _, days_to_expiry in edges:
        dist_norm = dist_km / 100.0
        # Higher urgency bonus if the batch expires sooner (within 60 days)
        expiry_urgency = max(0.0, (60.0 - min(60, days_to_expiry)) / 60.0)
        cost_coeff = (weight_transport_cost * dist_norm) - (weight_expiry_saving * expiry_urgency)
        objective.SetCoefficient(x[(d_idx, r_idx)], cost_coeff)

    objective.SetMinimization()
    status = solver.Solve()

    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        # INFEASIBLE / UNBOUNDED / ABNORMAL / NOT_SOLVED -> deterministic fallback
        return [], True

    allocations: list[AllocationTuple] = []
    for d_idx, r_idx, dist_km, transport_days, _ in edges:
        qty = int(round(x[(d_idx, r_idx)].solution_value()))
        if qty > 0:
            allocations.append((d_idx, r_idx, qty, dist_km, transport_days))
    return allocations, False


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

    # Filter eligible edges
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
                expiry_validation=f"Valid ({days_to_exp}d remaining; exceeds {transport_days}d transit + {min_usage_buffer_days}d buffer)",
                expected_benefit=f"Extends receiver coverage by +{added_days} days; preserves donor safety stock ({d_after} >= {d.safety_stock})",
                validation_status="Validated",
                reason=(
                    f"{r.facility_name} faces shortage ({r.usable_stock} units, {r.daily_demand:.1f}/day); "
                    f"{d.facility_name} holds {d.eligible_surplus} surplus units above safety stock."
                ),
                priority=priority,
            )
        )

    return plans
