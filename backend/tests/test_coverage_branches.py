"""Targeted branch-lift tests for defensive guards in split modules.

Covers the string-default DDL branch in database.reconcile, the empty/
censored feature-matrix fallbacks in ml.features/forecasting, and the
solver failure branches (oversized instance, missing solver, solver
construction failure, non-optimal status) in algorithms._solver.
"""

from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
from sqlalchemy import create_engine, inspect, text

from app.algorithms import _solver
from app.algorithms.optimization import DonorBatchOption, ReceiverNeed, optimize_redistribution
from app.database.reconcile import reconcile_vercel_schema
from app.ml.features import _build_lag_features, _feature_row
from app.ml.forecasting import _uncertainty_band, forecast_daily_demand

REF = date(2026, 12, 9)


def _donor(**overrides):
    """Donor batch option with sane defaults for solver-branch tests."""
    values = dict(
        facility_id=2,
        facility_name="Facility B",
        latitude=12.9784,
        longitude=77.6408,
        total_usable_stock=100,
        safety_stock=10,
        eligible_surplus=55,
        batch_id=11,
        batch_number="B-VALID",
        batch_quantity=60,
        batch_expiry_date=REF + timedelta(days=120),
        storage_requirements="Room Temperature (15-25C)",
    )
    values.update(overrides)
    return DonorBatchOption(**values)


def _receiver(**overrides):
    """Receiver need with sane defaults for solver-branch tests."""
    values = dict(
        facility_id=1,
        facility_name="Facility A",
        latitude=12.9716,
        longitude=77.5946,
        usable_stock=5,
        safety_stock=10,
        daily_demand=2.0,
        requirement_qty=33,
        storage_requirements="Room Temperature (15-25C)",
    )
    values.update(overrides)
    return ReceiverNeed(**values)


def test_reconcile_adds_string_default_columns(tmp_path, monkeypatch):
    """String-scalar defaults (e.g. '{}') get quoted DEFAULT literals."""
    import alembic.command

    eng = create_engine(f"sqlite:///{tmp_path}/partial.db")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE predictions (id INTEGER PRIMARY KEY)"))
    monkeypatch.setattr(alembic.command, "stamp", lambda cfg, rev: None)
    reconcile_vercel_schema(eng)
    cols = {c["name"]: c for c in inspect(eng).get_columns("predictions")}
    assert "model_feature_importances" in cols
    assert "confidence_note" in cols
    eng.dispose()


def test_feature_row_target_date_branches():
    """In-range target date and empty-dates fallback both resolve a date."""
    y = np.arange(30, dtype=float)
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(30)]
    in_range = _feature_row(y, 25, dates)
    assert in_range.shape == (19,)
    empty_dates = _feature_row(y, 25, [])
    assert empty_dates.shape == (19,)


def test_build_lag_features_all_censored_returns_empty():
    """Censoring every target row yields the empty-matrix early return."""
    y = np.arange(40, dtype=float)
    X, targets = _build_lag_features(y, censored=[True] * 40)
    assert X.shape == (0, 19)
    assert targets.shape == (0,)


def test_uncertainty_band_empty_residuals_and_short_censored_series():
    """Empty residuals collapse the band; <6 usable rows fall back to MA."""
    assert _uncertainty_band(5.0, np.empty(0, dtype=float)) == (5.0, 5.0)
    censored = [True] * 28 + [False] * 2 + [True] * 10
    result = forecast_daily_demand([3] * 40, censored=censored)
    assert result.model_name == "Moving Average (Baseline)"
    assert "Insufficient lagged samples" in result.confidence_note


def test_solver_oversized_instance_skips_solver():
    """Edges beyond MAX_SOLVER_EDGES return the fallback signal immediately."""
    edges = [(0, 0, 1.0, 0.27, 120)] * (_solver.MAX_SOLVER_EDGES + 1)
    allocations, failed = _solver._ortools_allocate([_donor()], [_receiver()], edges, 1.0, 10.0, 3.0)
    assert allocations == []
    assert failed is True


def test_solver_missing_pywraplp_returns_failure(monkeypatch):
    """An unavailable pywraplp module reports failure (FEFO fallback upstream)."""
    monkeypatch.setattr(_solver, "_load_pywraplp", lambda: None)
    allocations, failed = _solver._ortools_allocate(
        [_donor()], [_receiver()], [(0, 0, 1.0, 0.27, 120)], 1.0, 10.0, 3.0
    )
    assert allocations == []
    assert failed is True


def test_solver_factory_returns_none(monkeypatch):
    """CreateSolver returning None reports failure instead of raising."""
    fake = SimpleNamespace(
        Solver=SimpleNamespace(CreateSolver=lambda name: None, OPTIMAL=0, FEASIBLE=1)
    )
    monkeypatch.setattr(_solver, "_pywraplp", fake)
    allocations, failed = _solver._ortools_allocate(
        [_donor()], [_receiver()], [(0, 0, 1.0, 0.27, 120)], 1.0, 10.0, 3.0
    )
    assert allocations == []
    assert failed is True


class _FakeVar:
    """Minimal linear-expression stand-in for solver-branch tests."""

    def __add__(self, other):
        return self

    def __radd__(self, other):
        return self

    def __le__(self, other):
        return object()

    def __eq__(self, other):
        return True

    def solution_value(self):
        return 0.0


class _FakeObjective:
    """No-op solver objective for solver-branch tests."""

    def SetCoefficient(self, var, coefficient):
        return None

    def SetMinimization(self):
        return None


def test_solver_nonoptimal_status_returns_failure(monkeypatch):
    """A non-optimal/non-feasible status reports failure (FEFO fallback upstream)."""
    fake_solver = SimpleNamespace(
        SetTimeLimit=lambda ms: None,
        IntVar=lambda lb, ub, name: _FakeVar(),
        NumVar=lambda lb, ub, name: _FakeVar(),
        Add=lambda constraint: constraint,
        Objective=lambda: _FakeObjective(),
        Solve=lambda: 99,
    )
    fake = SimpleNamespace(
        Solver=SimpleNamespace(
            CreateSolver=lambda name: fake_solver, OPTIMAL=0, FEASIBLE=1
        )
    )
    monkeypatch.setattr(_solver, "_pywraplp", fake)
    allocations, failed = _solver._ortools_allocate(
        [_donor()], [_receiver()], [(0, 0, 1.0, 0.27, 120)], 1.0, 10.0, 3.0
    )
    assert allocations == []
    assert failed is True


def test_optimize_skips_zero_quantity_donor_batch():
    """A donor batch with zero quantity contributes no edges to the plan."""
    plans = optimize_redistribution([_donor(batch_quantity=0)], [_receiver()], REF)
    assert plans == []
