"""Uncertainty bands, ML feature attribution, forecast cache, solver guard
and version-keyed expiry cache proofs."""

from datetime import date, timedelta

from app.algorithms.optimization import (
    DonorBatchOption,
    ReceiverNeed,
    optimize_redistribution,
)
from app.algorithms.stockout import calculate_days_of_stock, evaluate_stockout
from app.ml.forecasting import (
    FEATURE_NAMES,
    clear_forecast_cache,
    forecast_cache_key,
    forecast_daily_demand,
)
from app.services import expiry_service
from app.services.expiry_service import get_data_version, invalidate_expiry_cache

NOISY_SERIES = [5, 6, 4, 7, 5, 8, 6, 5, 7, 9, 6, 5, 4, 6, 7, 8, 5, 6, 7, 5] * 3


def test_forecast_uncertainty_band_brackets_prediction():
    clear_forecast_cache()
    result = forecast_daily_demand(NOISY_SERIES, medicine_id=991, facility_id=991)
    assert result.demand_low >= 0
    assert result.demand_high > result.demand_low
    assert result.demand_low <= result.predicted_daily_demand <= result.demand_high


def test_forecast_cache_keyed_by_series_and_scope():
    clear_forecast_cache()
    first = forecast_daily_demand(NOISY_SERIES, medicine_id=992, facility_id=992)
    second = forecast_daily_demand(NOISY_SERIES, medicine_id=992, facility_id=992)
    assert second is first
    assert forecast_cache_key(NOISY_SERIES, 992, 992) != forecast_cache_key(NOISY_SERIES, 993, 992)
    other_scope = forecast_daily_demand(NOISY_SERIES, medicine_id=993, facility_id=992)
    assert other_scope is not first
    assert other_scope.predicted_daily_demand == first.predicted_daily_demand


def test_feature_importances_are_real_and_separate_from_rules():
    clear_forecast_cache()
    result = forecast_daily_demand(NOISY_SERIES, medicine_id=994, facility_id=994)
    assert set(result.model_feature_importances) == set(FEATURE_NAMES)
    assert abs(sum(result.model_feature_importances.values()) - 1.0) < 0.01
    assert len(result.model_comparison) == 3


def test_moving_average_fallback_lag_weights():
    clear_forecast_cache()
    result = forecast_daily_demand([4, 4, 4], medicine_id=995, facility_id=995)
    assert result.model_name == "Moving Average (Baseline)"
    assert result.model_feature_importances["roll7_mean"] == 1.0
    assert result.demand_low <= result.predicted_daily_demand <= result.demand_high


def test_stockout_propagates_uncertainty_band():
    ref = date(2026, 12, 9)
    result = evaluate_stockout(
        usable_stock=100,
        average_daily_demand=10.0,
        lead_time_days=5,
        safety_stock=10,
        ref_date=ref,
        demand_low=5.0,
        demand_high=20.0,
    )
    assert result.dos_low == calculate_days_of_stock(100, 20.0)
    assert result.dos_high == calculate_days_of_stock(100, 5.0)
    assert result.stockout_date_earliest is not None
    assert result.predicted_stockout_date is not None
    assert result.stockout_date_latest is not None
    assert result.stockout_date_earliest < result.predicted_stockout_date < result.stockout_date_latest
    assert "Uncertainty band" in result.contributing_factors


def _donor(idx: int) -> DonorBatchOption:
    return DonorBatchOption(
        facility_id=1000 + idx,
        facility_name=f"Donor {idx}",
        latitude=12.97 + idx * 0.01,
        longitude=77.59 + idx * 0.01,
        total_usable_stock=500,
        safety_stock=10,
        eligible_surplus=200,
        batch_id=5000 + idx,
        batch_number=f"B-{idx}",
        batch_quantity=200,
        batch_expiry_date=date.today() + timedelta(days=300),
        storage_requirements="Room Temperature (15-25C)",
    )


def _receiver(idx: int) -> ReceiverNeed:
    return ReceiverNeed(
        facility_id=2000 + idx,
        facility_name=f"Receiver {idx}",
        latitude=12.90 + idx * 0.01,
        longitude=77.50 + idx * 0.01,
        usable_stock=5,
        safety_stock=50,
        daily_demand=5.0,
        requirement_qty=100,
        storage_requirements="Room Temperature (15-25C)",
    )


def test_oversized_instance_falls_back_to_fefo_allocator():
    donors = [_donor(i) for i in range(50)]
    receivers = [_receiver(i) for i in range(50)]  # 2500 candidate edges > guard
    plans = optimize_redistribution(donors, receivers, date.today())
    assert plans


def test_time_limited_small_instance_still_allocates():
    donors = [_donor(i) for i in range(3)]
    receivers = [_receiver(i) for i in range(3)]
    plans = optimize_redistribution(donors, receivers, date.today(), max_edges=2)
    assert plans
    assert all(p.recommended_quantity > 0 for p in plans)


def test_expiry_cache_is_version_keyed(client):
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "sysadmin@zeroout.ai", "password": "TestDemoPassword!26"},
    headers={"X-Token-Response": "bearer"})
    headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    resp = client.get("/api/expiry/overview?facility_id=2", headers=headers)
    assert resp.status_code == 200, resp.text
    assert expiry_service._expiry_overview_cache
    version = get_data_version()
    assert all(key_version == version for _scope, key_version in expiry_service._expiry_overview_cache)
    invalidate_expiry_cache()
    assert expiry_service._expiry_overview_cache == {}
    assert get_data_version() == version + 1


def test_forecast_cache_lru_evicts_oldest():
    from app.ml import forecasting as fc

    fc.clear_forecast_cache()
    first_key = fc.forecast_cache_key([1, 1, 1], medicine_id=7000, facility_id=7000)
    fc.forecast_daily_demand([1, 1, 1], medicine_id=7000, facility_id=7000)
    for i in range(fc.MAX_FORECAST_CACHE_ENTRIES + 5):
        fc.forecast_daily_demand([1, 1, i % 7 + 1], medicine_id=7000 + i, facility_id=7000)
    assert len(fc._forecast_cache) <= fc.MAX_FORECAST_CACHE_ENTRIES
    assert first_key not in fc._forecast_cache


def test_expiry_cache_race_result_is_not_stored_under_new_version(client, monkeypatch):
    import app.services.expiry_service as expiry_svc

    headers_resp = client.post(
        "/api/auth/login",
        json={"email": "sysadmin@zeroout.ai", "password": "TestDemoPassword!26"},
        headers={"X-Token-Response": "bearer"},
    )
    headers = {"Authorization": f"Bearer {headers_resp.json()['access_token']}"}

    expiry_svc.invalidate_expiry_cache()
    original = expiry_svc.analyze_fefo_batches
    bumped = {"done": False}

    def racing_analyze(*args, **kwargs):
        result = original(*args, **kwargs)
        if not bumped["done"]:
            bumped["done"] = True
            expiry_svc.bump_data_version()
        return result

    monkeypatch.setattr(expiry_svc, "analyze_fefo_batches", racing_analyze)
    resp = client.get("/api/expiry/overview?facility_id=2", headers=headers)
    assert resp.status_code == 200, resp.text
    assert expiry_svc._expiry_overview_cache == {}

    monkeypatch.undo()
    resp2 = client.get("/api/expiry/overview?facility_id=2", headers=headers)
    assert resp2.status_code == 200, resp2.text
    assert expiry_svc._expiry_overview_cache
