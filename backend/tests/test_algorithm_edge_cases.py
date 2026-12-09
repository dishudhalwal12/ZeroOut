"""Edge-case and regression tests for the deterministic ZeroOut algorithms.

These are pure-function tests: no database, no network, no model downloads.
"""

from datetime import date, timedelta

import pytest

from app.algorithms import optimization
from app.algorithms.expiry import (
    ACTION_DISPOSE,
    ACTION_PRIORITIZE_FEFO,
    ACTION_REDUCE_REORDER,
    ACTION_SAFE_HOLD,
    ACTION_URGENT_REDISTRIBUTE,
    analyze_fefo_batches,
    classify_expiry_category,
    recommend_expiry_action,
)
from app.algorithms.optimization import (
    DonorBatchOption,
    ReceiverNeed,
    estimate_transport_days,
    haversine_km,
    optimize_redistribution,
)
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import (
    IncomingStock,
    calculate_days_of_stock,
    calculate_reorder_point,
    classify_stockout_risk,
    evaluate_stockout,
    project_stockout_date,
)

REF = date(2026, 12, 9)


def _receiver(**overrides):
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


def _donor(**overrides):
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


# --------------------------------------------------------------------------- #
# Stockout: DOS, ROP, risk tiers and projection
# --------------------------------------------------------------------------- #
def test_days_of_stock_zero_stock_returns_zero():
    assert calculate_days_of_stock(0, 5.0) == 0.0
    assert calculate_days_of_stock(-10, 5.0) == 0.0


def test_days_of_stock_zero_demand_returns_none():
    assert calculate_days_of_stock(100, 0.0) is None


def test_days_of_stock_rounds_to_two_decimals():
    assert calculate_days_of_stock(10, 3.0) == 3.33


def test_reorder_point_lead_time_math():
    # ROP = demand * lead time + safety stock
    assert calculate_reorder_point(4.0, 7, 20) == 48.0
    assert calculate_reorder_point(0.0, 7, 20) == 20.0


def test_reorder_point_negative_inputs_are_clamped():
    assert calculate_reorder_point(-5.0, -3, -10) == 0.0


def test_risk_zero_stock_is_critical():
    assert classify_stockout_risk(0, 0.0, 10.0, 5, 7, 2.0) == "Critical"


def test_risk_zero_demand_is_low():
    assert classify_stockout_risk(500, 999.0, 10.0, 5, 7, 0.0) == "Low"


def test_risk_critical_within_three_days():
    assert classify_stockout_risk(6, 3.0, 30.0, 5, 7, 2.0) == "Critical"


def test_risk_high_within_lead_time():
    assert classify_stockout_risk(12, 6.0, 30.0, 5, 7, 2.0) == "High"


def test_risk_medium_within_lead_time_plus_seven():
    assert classify_stockout_risk(26, 13.0, 30.0, 5, 7, 2.0) == "Medium"


def test_risk_low_when_healthy():
    assert classify_stockout_risk(400, 200.0, 30.0, 5, 7, 2.0) == "Low"


def test_critical_medicine_bonus_tightens_threshold():
    # DOS of 3.5 days: Critical for a Critical medicine (3+1), High for Essential.
    assert classify_stockout_risk(7, 3.5, 30.0, 5, 7, 2.0, "Critical") == "Critical"
    assert classify_stockout_risk(7, 3.5, 30.0, 5, 7, 2.0, "Essential") == "High"


def test_projection_returns_ref_date_when_stock_is_zero():
    assert project_stockout_date(0, 2.0, REF) == REF


def test_projection_returns_none_without_demand():
    assert project_stockout_date(50, 0.0, REF) is None


def test_projection_counts_incoming_orders():
    # 10 units, 2/day -> day 5. A delivery on day 3 of +10 pushes it to day 8.
    without = project_stockout_date(10, 2.0, REF)
    with_delivery = project_stockout_date(
        10, 2.0, REF, incoming_orders=[IncomingStock(REF + timedelta(days=3), 10)]
    )
    assert without == REF + timedelta(days=5)
    assert with_delivery == REF + timedelta(days=10)


def test_projection_ignores_past_and_zero_incoming_orders():
    result = project_stockout_date(
        4,
        2.0,
        REF,
        incoming_orders=[
            IncomingStock(REF - timedelta(days=1), 100),
            IncomingStock(REF + timedelta(days=1), 0),
        ],
    )
    assert result == REF + timedelta(days=2)


def test_evaluate_stockout_reports_contributing_factors():
    result = evaluate_stockout(
        usable_stock=0,
        average_daily_demand=2.0,
        lead_time_days=7,
        safety_stock=10,
        ref_date=REF,
        criticality="Critical",
    )
    assert result.risk_level == "Critical"
    assert "Zero usable inventory" in result.contributing_factors
    assert "Medicine criticality: Critical" in result.contributing_factors
    assert result.predicted_stockout_date == REF


def test_evaluate_stockout_healthy_has_positive_message():
    result = evaluate_stockout(
        usable_stock=1000,
        average_daily_demand=1.0,
        lead_time_days=7,
        safety_stock=10,
        ref_date=REF,
    )
    assert result.risk_level == "Low"
    assert "Healthy coverage" in result.contributing_factors


# --------------------------------------------------------------------------- #
# Expiry: FEFO + deterministic recommended actions
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "days,category",
    [(-1, "Expired"), (0, "Expired"), (1, "Critical"), (15, "Critical"),
     (16, "Approaching Expiry"), (45, "Approaching Expiry"), (46, "Safe")],
)
def test_expiry_category_boundaries(days, category):
    assert classify_expiry_category(REF + timedelta(days=days), REF) == category


def test_action_dispose_for_expired_batch():
    action, rationale = recommend_expiry_action(-3, 40, 40)
    assert action == ACTION_DISPOSE
    assert "dispose" in rationale.lower()


def test_action_urgent_redistribute_for_critical_window():
    action, rationale = recommend_expiry_action(9, 40, 25)
    assert action == ACTION_URGENT_REDISTRIBUTE
    assert "25" in rationale and "redistribution" in rationale.lower() and "subject to" in rationale.lower()


def test_action_prioritize_fefo_when_critical_window_fully_consumed():
    action, _ = recommend_expiry_action(10, 20, 0)
    assert action == ACTION_PRIORITIZE_FEFO


def test_action_prioritize_fefo_for_approaching_window():
    action, _ = recommend_expiry_action(30, 100, 12)
    assert action == ACTION_PRIORITIZE_FEFO


def test_action_approaching_window_wording_for_clearing_batch():
    action, rationale = recommend_expiry_action(30, 100, 0)
    assert action == ACTION_PRIORITIZE_FEFO
    assert rationale == (
        "Batch is in the 16–45 day approaching-expiry window with 30 day(s) "
        "remaining; monitor demand and prioritize FEFO rotation."
    )


def test_action_reduce_reorder_for_safe_batch_with_wastage():
    action, rationale = recommend_expiry_action(200, 500, 90)
    assert action == ACTION_REDUCE_REORDER
    assert "reorder" in rationale.lower()


def test_action_safe_hold_when_no_wastage():
    action, _ = recommend_expiry_action(200, 500, 0)
    assert action == ACTION_SAFE_HOLD


def test_action_safe_hold_for_zero_quantity_batch():
    action, _ = recommend_expiry_action(200, 0, 0)
    assert action == ACTION_SAFE_HOLD


def test_fefo_batches_carry_recommended_action():
    results = analyze_fefo_batches(
        [
            {"id": 1, "batch_number": "B1", "quantity": 50,
             "expiry_date": REF + timedelta(days=5)},
            {"id": 2, "batch_number": "B2", "quantity": 50,
             "expiry_date": REF + timedelta(days=400)},
            {"id": 3, "batch_number": "B3", "quantity": 10,
             "expiry_date": REF - timedelta(days=2)},
        ],
        daily_demand=2.0,
        ref_date=REF,
    )
    by_id = {r.batch_id: r for r in results}
    assert by_id[3].recommended_action == ACTION_DISPOSE
    assert by_id[3].quantity_at_risk == 10
    assert by_id[1].recommended_action in (
        ACTION_URGENT_REDISTRIBUTE,
        ACTION_PRIORITIZE_FEFO,
    )
    assert all(r.action_rationale for r in results)


def test_fefo_sorts_by_earliest_expiry():
    results = analyze_fefo_batches(
        [
            {"id": 2, "batch_number": "B2", "quantity": 5,
             "expiry_date": REF + timedelta(days=80)},
            {"id": 1, "batch_number": "B1", "quantity": 5,
             "expiry_date": REF + timedelta(days=20)},
        ],
        daily_demand=0.0,
        ref_date=REF,
    )
    assert [r.batch_id for r in results] == [1, 2]


# --------------------------------------------------------------------------- #
# Optimization: constraints, fallbacks, geometry
# --------------------------------------------------------------------------- #
def test_haversine_and_transport_estimate():
    distance = haversine_km(12.9716, 77.5946, 12.9784, 77.6408)
    assert 4.0 < distance < 6.5
    assert estimate_transport_days(distance) >= 0.25


def test_redistribution_returns_empty_without_donors_or_receivers():
    assert optimize_redistribution([], [_receiver()], REF) == []
    assert optimize_redistribution([_donor()], [], REF) == []


def test_redistribution_excludes_storage_mismatch():
    donor = _donor(storage_requirements="Cold Chain (2-8C)")
    assert optimize_redistribution([donor], [_receiver()], REF) == []


def test_redistribution_excludes_same_facility():
    donor = _donor(facility_id=1)
    assert optimize_redistribution([donor], [_receiver()], REF) == []


def test_redistribution_excludes_batch_expiring_before_transport_buffer():
    donor = _donor(batch_expiry_date=REF + timedelta(days=5))
    assert optimize_redistribution([donor], [_receiver()], REF) == []


def test_redistribution_fallback_when_ortools_reports_infeasible(monkeypatch):
    monkeypatch.setattr(optimization, "_ortools_allocate", lambda *a, **k: ([], True))
    plans = optimize_redistribution([_donor()], [_receiver()], REF)
    assert len(plans) == 1
    assert plans[0].recommended_quantity == 33


def test_redistribution_fallback_when_ortools_unavailable(monkeypatch):
    monkeypatch.setattr(optimization, "ORTOOLS_AVAILABLE", False)
    plans = optimize_redistribution([_donor()], [_receiver()], REF)
    assert len(plans) == 1
    assert plans[0].recommended_quantity == 33
    assert plans[0].validation_status == "Validated"


def test_greedy_fallback_respects_facility_surplus_and_receiver_need():
    low_surplus = _donor(eligible_surplus=7, batch_quantity=60)
    plans = optimization._greedy_fefo_allocate(
        [low_surplus], [_receiver()], [(0, 0, 5.0, 0.27, 120)]
    )
    assert plans == [(0, 0, 7, 5.0, 0.27)]


def test_greedy_fallback_is_deterministic_fefo_then_distance():
    donor_a = _donor(batch_id=1, batch_quantity=10, batch_expiry_date=REF + timedelta(days=60))
    donor_b = _donor(batch_id=2, batch_quantity=10, batch_expiry_date=REF + timedelta(days=30))
    edges = [
        (0, 0, 1.0, 0.25, 60),   # nearer but expires later
        (1, 0, 9.0, 0.28, 30),   # farther but expires sooner -> FEFO wins
    ]
    allocations = optimization._greedy_fefo_allocate([donor_a, donor_b], [_receiver()], edges)
    assert allocations[0][0] == 1


def test_redistribution_plan_reports_stock_transitions():
    plans = optimize_redistribution([_donor()], [_receiver()], REF, min_usage_buffer_days=7)
    plan = plans[0]
    assert plan.donor_stock_before == 100
    assert plan.donor_stock_after == 100 - plan.recommended_quantity
    assert plan.donor_stock_after >= plan.donor_safety_stock
    assert plan.receiver_stock_after == 5 + plan.recommended_quantity
    assert "Valid" in plan.expiry_validation


# --------------------------------------------------------------------------- #
# Procurement
# --------------------------------------------------------------------------- #
def test_procurement_no_purchase_when_fully_covered():
    plan = calculate_procurement(
        usable_stock=500, daily_demand=2.0, safety_stock=50, lead_time_days=7,
        planning_period_days=30, confirmed_incoming_qty=0,
        planned_redistribution_in_qty=0, unit_price=10.0, ref_date=REF,
    )
    assert plan.recommended_quantity == 0
    assert plan.urgency == "none"
    assert plan.required_by_date is None


def test_procurement_includes_safety_stock_and_subtracts_incoming():
    plan = calculate_procurement(
        usable_stock=100, daily_demand=5.0, safety_stock=50, lead_time_days=7,
        planning_period_days=30, confirmed_incoming_qty=40,
        planned_redistribution_in_qty=10, unit_price=2.5, ref_date=REF,
    )
    # 5*30 + 50 - 100 - 40 - 10 = 50
    assert plan.recommended_quantity == 50
    assert plan.estimated_cost == 125.0
    assert plan.urgency == "medium"


def test_procurement_critical_when_dos_below_lead_time():
    plan = calculate_procurement(
        usable_stock=10, daily_demand=5.0, safety_stock=50, lead_time_days=7,
        planning_period_days=30, confirmed_incoming_qty=0,
        planned_redistribution_in_qty=0, unit_price=1.0, ref_date=REF,
    )
    assert plan.urgency == "critical"


def test_procurement_required_by_date_uses_lead_time():
    stockout = REF + timedelta(days=30)
    plan = calculate_procurement(
        usable_stock=10, daily_demand=5.0, safety_stock=50, lead_time_days=7,
        planning_period_days=30, confirmed_incoming_qty=0,
        planned_redistribution_in_qty=0, unit_price=1.0, ref_date=REF,
        predicted_stockout_date=stockout,
    )
    assert plan.required_by_date == stockout - timedelta(days=7)


def test_procurement_never_negative_with_over_supply():
    plan = calculate_procurement(
        usable_stock=1000, daily_demand=1.0, safety_stock=10, lead_time_days=7,
        planning_period_days=30, confirmed_incoming_qty=5000,
        planned_redistribution_in_qty=0, unit_price=1.0, ref_date=REF,
    )
    assert plan.recommended_quantity == 0
    assert plan.estimated_cost == 0.0
