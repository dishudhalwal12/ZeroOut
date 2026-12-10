"""OR-Tools CBC solver adapter for redistribution optimization.

Structural protocols for the untyped ``ortools`` surface plus the
lazy ``pywraplp`` loader and the MIP allocation solve. The solver is
hard-bounded (``SOLVER_TIME_LIMIT_MS`` and ``MAX_SOLVER_EDGES``) so an
oversized instance can never stall a request; callers fall back to the
deterministic FEFO allocator in ``app.algorithms.optimization``
whenever this module reports failure. Importing this module never
imports ``ortools`` (lazy, on first solve) to keep serverless cold
starts fast.
"""

from __future__ import annotations

from typing import Protocol, cast

from app.algorithms._plan_types import AllocationTuple, DonorBatchOption, EdgeTuple, ReceiverNeed


class _SolverConstraint(Protocol):
    """Opaque OR-Tools constraint handle returned by solver.Add."""
    pass


class _LinearExpression(Protocol):
    """A solver variable or linear combination of variables.

    ``__eq__`` is intentionally not overridden here: OR-Tools overloads it
    at runtime to build constraints, and ``solver.Add`` accepts the result
    opaquely; typing it would clash with ``object.__eq__``.
    """

    def solution_value(self) -> float:
        """Numeric value of this variable/expression in the current solution."""
        ...
    def __add__(self, other: object) -> _LinearExpression:
        """Build a linear combination (OR-Tools overloads the operator at runtime)."""
        ...
    def __radd__(self, other: object) -> _LinearExpression:
        """Reflected linear combination, e.g. sum(...) starting from int 0."""
        ...
    def __le__(self, other: float) -> _SolverConstraint:
        """Build a <= constraint (OR-Tools overloads the operator at runtime)."""
        ...


class _SolverObjective(Protocol):
    """Objective handle for setting coefficients and minimization direction."""
    def SetCoefficient(self, var: _LinearExpression, coefficient: float) -> None:
        """Set the objective coefficient of one variable."""
        ...
    def SetMinimization(self) -> None:
        """Minimize the objective (all ZeroOut solver runs are minimization)."""
        ...



class _Solver(Protocol):
    """Structural protocol for the pywraplp Solver surface used by _ortools_allocate."""
    def SetTimeLimit(self, milliseconds: int) -> None:
        """Hard wall-clock limit in milliseconds for the solve."""
        ...
    def IntVar(self, lb: float, ub: float, name: str) -> _LinearExpression:
        """Create an integer variable bounded by [lb, ub]."""
        ...
    def NumVar(self, lb: float, ub: float, name: str) -> _LinearExpression:
        """Create a continuous variable bounded by [lb, ub] (used for unmet demand)."""
        ...
    def Add(self, constraint: object) -> _SolverConstraint:
        """Add a constraint built from an overloaded linear-expression comparison."""
        ...
    def Objective(self) -> _SolverObjective:
        """Return the solver objective handle."""
        ...
    def Solve(self) -> int:
        """Run the solver; returns a status code (OPTIMAL/FEASIBLE on success)."""
        ...


class _SolverFactory(Protocol):
    """Factory surface exposing CreateSolver plus OPTIMAL/FEASIBLE status codes."""
    OPTIMAL: int
    FEASIBLE: int

    @staticmethod
    def CreateSolver(name: str) -> _Solver | None:
        """Create a named solver (e.g. CBC) or None when unavailable."""
        ...


class _Pywraplp(Protocol):
    """Structural type of the lazily imported ortools.linear_solver.pywraplp module."""
    Solver: _SolverFactory


# Lazy OR-Tools: the solver library is imported on first use inside
# _load_pywraplp(), not at module import, so importing the FastAPI app on a
# serverless cold start does not pay the ortools import cost. Whether the
# solver runs at all is the caller's decision (optimization.py owns the
# ORTOOLS_AVAILABLE kill-switch and passes it per call).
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
# Batches expiring within this window get the maximum expiry-urgency bonus.
EXPIRY_URGENCY_WINDOW_DAYS = 60.0


def _build_mip_model(
    solver: _Solver,
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    edges: list[EdgeTuple],
    weight_transport_cost: float,
    weight_unmet_demand: float,
    weight_expiry_saving: float,
) -> dict[tuple[int, int], _LinearExpression]:
    """Create allocation/unmet variables, constraints, and the minimized objective."""
    x: dict[tuple[int, int], _LinearExpression] = {}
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
        # Higher urgency bonus if the batch expires sooner (within the window)
        expiry_urgency = max(
            0.0,
            (EXPIRY_URGENCY_WINDOW_DAYS - min(EXPIRY_URGENCY_WINDOW_DAYS, days_to_expiry))
            / EXPIRY_URGENCY_WINDOW_DAYS,
        )
        cost_coeff = (weight_transport_cost * dist_norm) - (weight_expiry_saving * expiry_urgency)
        objective.SetCoefficient(x[(d_idx, r_idx)], cost_coeff)
    objective.SetMinimization()
    return x


def _extract_solver_allocations(
    x: dict[tuple[int, int], _LinearExpression], edges: list[EdgeTuple]
) -> list[AllocationTuple]:
    """Positive allocation variables from a successful solve, in edge order."""
    allocations: list[AllocationTuple] = []
    for d_idx, r_idx, dist_km, transport_days, _ in edges:
        qty = int(round(x[(d_idx, r_idx)].solution_value()))
        if qty > 0:
            allocations.append((d_idx, r_idx, qty, dist_km, transport_days))
    return allocations


def _ortools_allocate(
    donors: list[DonorBatchOption],
    receivers: list[ReceiverNeed],
    edges: list[EdgeTuple],
    weight_transport_cost: float,
    weight_unmet_demand: float,
    weight_expiry_saving: float,
    ortools_available: bool = True,
) -> tuple[list[AllocationTuple], bool]:
    """Solve the redistribution MIP with CBC.

    Returns ``(allocations, failed)``. ``failed`` is True whenever the engine is
    unavailable or the solver returns a non-optimal/non-feasible status, so the
    caller can fall back to the deterministic FEFO plan instead of silently
    returning an empty proposal list.
    """
    if not ortools_available:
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
    x = _build_mip_model(
        solver, donors, receivers, edges, weight_transport_cost, weight_unmet_demand, weight_expiry_saving
    )
    status = solver.Solve()
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        # INFEASIBLE / UNBOUNDED / ABNORMAL / NOT_SOLVED -> deterministic fallback
        return [], True
    return _extract_solver_allocations(x, edges), False
