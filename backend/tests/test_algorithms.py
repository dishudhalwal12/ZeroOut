from datetime import date, timedelta

from app.algorithms.expiry import analyze_fefo_batches, classify_expiry_category
from app.algorithms.optimization import DonorBatchOption, ReceiverNeed, optimize_redistribution
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.ml.forecasting import forecast_daily_demand


def test_stockout_normal_and_zero_cases():
    ref = date(2026, 12, 5)
    # Normal consumption: 5 units, 2/day -> 2.5 days -> Critical
    res = evaluate_stockout(
        usable_stock=5,
        average_daily_demand=2.0,
        lead_time_days=7,
        safety_stock=10,
        ref_date=ref,
        criticality="Critical",
    )
    assert res.days_of_stock == 2.5
    assert res.risk_level == "Critical"
    assert res.predicted_stockout_date == ref + timedelta(days=3)
    assert res.reorder_point == 24.0

    # Zero consumption -> DOS None (unbounded), Low risk, no stockout date
    zero_demand = evaluate_stockout(
        usable_stock=50,
        average_daily_demand=0.0,
        lead_time_days=7,
        safety_stock=10,
        ref_date=ref,
    )
    assert zero_demand.days_of_stock is None
    assert zero_demand.risk_level == "Low"
    assert zero_demand.predicted_stockout_date is None

    # Zero stock -> Critical
    zero_stock = evaluate_stockout(
        usable_stock=0,
        average_daily_demand=3.0,
        lead_time_days=7,
        safety_stock=10,
        ref_date=ref,
    )
    assert zero_stock.days_of_stock == 0.0
    assert zero_stock.risk_level == "Critical"


def test_stockout_incoming_stock_and_demand_spike():
    ref = date(2026, 12, 5)
    # Incoming PO extends stockout date
    without_po = evaluate_stockout(10, 5.0, 5, 10, ref)
    with_po = evaluate_stockout(
        10,
        5.0,
        5,
        10,
        ref,
        incoming_orders=[IncomingStock(delivery_date=ref + timedelta(days=1), quantity=25)],
    )
    assert without_po.predicted_stockout_date == ref + timedelta(days=2)
    assert with_po.predicted_stockout_date == ref + timedelta(days=7)

    # Supplier delay (higher lead time -> higher ROP and higher risk)
    delayed = evaluate_stockout(40, 4.0, lead_time_days=14, safety_stock=10, ref_date=ref)
    assert delayed.reorder_point == 66.0
    assert delayed.risk_level == "High"


def test_expiry_fefo_and_categories():
    ref = date(2026, 12, 5)
    assert classify_expiry_category(ref - timedelta(days=1), ref) == "Expired"
    assert classify_expiry_category(ref + timedelta(days=10), ref) == "Critical"
    assert classify_expiry_category(ref + timedelta(days=30), ref) == "Approaching Expiry"
    assert classify_expiry_category(ref + timedelta(days=90), ref) == "Safe"

    batches = [
        {"id": 1, "batch_number": "B-EXP", "quantity": 10, "expiry_date": ref - timedelta(days=2)},
        {"id": 2, "batch_number": "B-CRIT", "quantity": 30, "expiry_date": ref + timedelta(days=10)},
        {"id": 3, "batch_number": "B-SAFE", "quantity": 50, "expiry_date": ref + timedelta(days=100)},
    ]
    # Daily demand 2/day: B-CRIT (10d * 2 = 20 consumed, 10 at risk); B-SAFE (100d * 2 = 200 total - 20 = 180 >= 50 -> 0 at risk)
    fefo = analyze_fefo_batches(batches, daily_demand=2.0, ref_date=ref)
    assert fefo[0].expiry_category == "Expired"
    assert fefo[0].quantity_at_risk == 10
    assert fefo[1].expected_consumed_before_expiry == 20
    assert fefo[1].quantity_at_risk == 10
    assert fefo[2].quantity_at_risk == 0


def test_redistribution_constraints_and_optimization():
    ref = date(2026, 12, 5)
    receiver = ReceiverNeed(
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

    # Expired donor batch must be excluded
    expired_donor = DonorBatchOption(
        facility_id=2,
        facility_name="Facility B",
        latitude=12.9784,
        longitude=77.6408,
        total_usable_stock=100,
        safety_stock=10,
        eligible_surplus=55,
        batch_id=10,
        batch_number="B-EXP",
        batch_quantity=50,
        batch_expiry_date=ref - timedelta(days=1),
        storage_requirements="Room Temperature (15-25C)",
    )
    assert optimize_redistribution([expired_donor], [receiver], ref) == []

    # Valid donor batch
    valid_donor = DonorBatchOption(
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
        batch_expiry_date=ref + timedelta(days=120),
        storage_requirements="Room Temperature (15-25C)",
    )
    plans = optimize_redistribution([valid_donor], [receiver], ref)
    assert len(plans) == 1
    assert plans[0].recommended_quantity == 33
    assert plans[0].donor_stock_after >= valid_donor.safety_stock


def test_procurement_calculations():
    ref = date(2026, 12, 5)
    # Demand 3/day * 30d = 90 + 15 safety - 4 usable - 0 incoming = 101
    plan = calculate_procurement(
        usable_stock=4,
        daily_demand=3.0,
        safety_stock=15,
        lead_time_days=7,
        planning_period_days=30,
        confirmed_incoming_qty=0,
        planned_redistribution_in_qty=0,
        unit_price=100.0,
        ref_date=ref,
        predicted_stockout_date=ref + timedelta(days=2),
    )
    assert plan.recommended_quantity == 101
    assert plan.urgency == "critical"

    # With incoming PO of 120 units -> no procurement needed
    no_need = calculate_procurement(
        usable_stock=4,
        daily_demand=3.0,
        safety_stock=15,
        lead_time_days=7,
        planning_period_days=30,
        confirmed_incoming_qty=120,
        planned_redistribution_in_qty=0,
        unit_price=100.0,
        ref_date=ref,
    )
    assert no_need.recommended_quantity == 0


def test_ml_forecasting_baseline_and_ml_comparison():
    # Insufficient data (<21 days) -> Moving Average fallback
    short_series = [5, 6, 5, 4, 6]
    res_short = forecast_daily_demand(short_series)
    assert "Moving Average" in res_short.model_name
    assert "Insufficient historical data" in res_short.confidence_note

    # Sufficient data (60 days) -> compares all 3 models with MAE/RMSE
    long_series = [10 + (i % 4) for i in range(60)]
    res_long = forecast_daily_demand(long_series)
    assert res_long.mae is not None
    assert res_long.rmse is not None
    assert len(res_long.model_comparison) == 3
