"""Demand forecasting: Moving Average baseline vs Random Forest vs Gradient Boosting.

Model card (see also README "Model Card & Backtest"):
  * Features (19): lags 1/2/3/7/14/21, rolling mean/std (7d/14d/28d),
    momentum (7d vs 14d, 7d vs 28d), outbreak-acceleration (weekly-mean
    second difference), cyclical sin/cos of day-of-week and day-of-year,
    and trend index. Calendar features use the series end date
    (``end_date`` param, default today). Stockout-censored target days
    (dispensed capped by zero stock) are excluded from training rows.
  * Random Forest: n_estimators=16, max_depth=5, min_samples_leaf=2,
    random_state=42. Small/depth-bounded trees keep per-pair training fast
    and reproducible on CPU while capturing nonlinear lag interactions.
  * Gradient Boosting: n_estimators=20, max_depth=3, learning_rate=0.15,
    subsample=0.9, random_state=42.
  * Selection: lowest RMSE on a chronological 80/20 holdout (no shuffling).
  * Uncertainty: 80% empirical residual interval (10th/90th percentile of
    holdout residuals) around the point forecast, floored at >= 0.
  * Simulated training data uses seed=42 (see app/utils/seed.py).

Lazy heavy imports: numpy/scikit-learn (and transitively SciPy) are imported
inside the functions that need them, not at module import. Importing the
FastAPI app therefore stays fast on serverless cold starts (Vercel freezes
instances between requests and re-imports on wake); the ML stack loads on
first forecast and is cached in ``sys.modules`` for the instance's life.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    import numpy as np

from app.ml.features import FEATURE_NAMES, _build_lag_features, _feature_row, _series_dates

_ROLL7_IDX = FEATURE_NAMES.index("roll7_mean")
# Minimum series length for ML training (warmup + a usable holdout).
ML_MIN_SERIES = 35

RF_PARAMS: dict[str, object] = {
    "n_estimators": 16,
    "max_depth": 5,
    "min_samples_leaf": 2,
    "random_state": 42,
    # Pinned for byte-identical results across runs/CPUs (tree order fixed).
    "n_jobs": 1,
}
# GradientBoostingRegressor is single-threaded by construction in
# scikit-learn (no n_jobs parameter); random_state=42 pins its determinism.
GB_PARAMS: dict[str, object] = {
    "n_estimators": 20,
    "max_depth": 3,
    "learning_rate": 0.15,
    "subsample": 0.9,
    "random_state": 42,
}

# Explicit lag weights attributed to the Moving Average fallback: the
# forecast is the mean of the last 7 days, so the roll7_mean feature
# carries all of the weight.
MOVING_AVERAGE_LAG_WEIGHTS: dict[str, float] = {name: 0.0 for name in FEATURE_NAMES} | {
    "roll7_mean": 1.0
}


class ModelMetrics(TypedDict):
    """MAE/RMSE pair for one candidate model (None metrics for the short-series fallback)."""
    model: str
    mae: float | None
    rmse: float | None


@dataclass(frozen=True)
class ForecastModelResult:
    """Selected forecast: point demand, 80% band, metrics, comparison table, feature importances, note."""
    predicted_daily_demand: float
    model_name: str
    mae: float | None
    rmse: float | None
    confidence_note: str
    model_comparison: list[ModelMetrics]
    demand_low: float = 0.0
    demand_high: float = 0.0
    model_feature_importances: dict[str, float] = field(default_factory=dict)


def _uncertainty_band(prediction: float, residuals: np.ndarray) -> tuple[float, float]:
    """80% empirical residual interval around ``prediction``, floored at 0."""
    import numpy as np

    if residuals.size == 0:
        return max(0.0, prediction), max(0.0, prediction)
    low_offset = float(np.percentile(residuals, 10))
    high_offset = float(np.percentile(residuals, 90))
    demand_low = max(0.0, prediction + low_offset)
    demand_high = max(demand_low, prediction + high_offset)
    return round(demand_low, 2), round(demand_high, 2)


# Bounded LRU: at most MAX_FORECAST_CACHE_ENTRIES trained forecasts are
# retained; least-recently-used entries are evicted first.
MAX_FORECAST_CACHE_ENTRIES = 1024
_forecast_cache: OrderedDict[str, ForecastModelResult] = OrderedDict()


def forecast_cache_key(
    daily_quantities: list[int],
    medicine_id: int | None = None,
    facility_id: int | None = None,
    end_date: date | None = None,
    censored: list[bool] | None = None,
) -> str:
    """
    SHA-256 cache key over (facility, medicine, end_date, censoring flags, series).

    Every change to history or censoring produces a different key, so a cached
    forecast is only reused for a byte-identical training input.
    """
    censor_sig = "".join("1" if c else "0" for c in censored) if censored else ""
    end_sig = end_date.isoformat() if end_date else ""
    payload = f"{facility_id}|{medicine_id}|{end_sig}|{censor_sig}|{','.join(str(int(q)) for q in daily_quantities)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clear_forecast_cache() -> None:
    """Drop every cached forecast (cold-refresh timing and tests)."""
    _forecast_cache.clear()



def forecast_daily_demand(
    daily_quantities: list[int],
    medicine_id: int | None = None,
    facility_id: int | None = None,
    end_date: date | None = None,
    censored: list[bool] | None = None,
) -> ForecastModelResult:
    """
    Forecast next-period average daily demand using chronological train/test split.
    Compares:
      1. Moving Average (7-day baseline)
      2. Random Forest Regressor
      3. Gradient Boosting Regressor
    Falls back to transparent Moving Average when < ML_MIN_SERIES observations exist.
    ``end_date`` anchors calendar features (default today); ``censored`` flags
    stockout-capped target days, excluded from training rows.
    Results are cached by a SHA-256 hash of scope, calendar anchor, censoring,
    and series so unchanged histories never redundantly retrain RF+GB.
    """
    cache_key = forecast_cache_key(daily_quantities, medicine_id, facility_id, end_date, censored)
    cached = _forecast_cache.get(cache_key)
    if cached is not None:
        _forecast_cache.move_to_end(cache_key)
        return cached
    result = _forecast_daily_demand_uncached(daily_quantities, end_date=end_date, censored=censored)
    _forecast_cache[cache_key] = result
    while len(_forecast_cache) > MAX_FORECAST_CACHE_ENTRIES:
        _forecast_cache.popitem(last=False)
    return result


def _fallback_result(
    series: np.ndarray, note: str, comparison: list[ModelMetrics]
) -> ForecastModelResult:
    """
    Transparent Moving Average result for short/empty series.

    Point forecast is the mean of the last up-to-7 days; the uncertainty band
    uses residuals of the last up-to-14 observations around that forecast.
    """
    import numpy as np

    n = len(series)
    ma_pred = float(max(0.0, series[-min(7, n):].mean())) if n else 0.0
    # Residuals of recent observations around the MA point forecast.
    residuals = series[-min(14, n):] - ma_pred if n else np.empty(0, dtype=float)
    demand_low, demand_high = _uncertainty_band(round(ma_pred, 2), residuals)
    return ForecastModelResult(
        predicted_daily_demand=round(ma_pred, 2),
        model_name="Moving Average (Baseline)",
        mae=None,
        rmse=None,
        confidence_note=note,
        model_comparison=comparison,
        demand_low=demand_low,
        demand_high=demand_high,
        model_feature_importances=dict(MOVING_AVERAGE_LAG_WEIGHTS),
    )


def _empty_history_result() -> ForecastModelResult:
    """Zero-demand result when no consumption history exists at all."""
    return ForecastModelResult(
        predicted_daily_demand=0.0,
        model_name="Moving Average (Baseline)",
        mae=None,
        rmse=None,
        confidence_note="No consumption history available; demand estimated as 0.0 units/day.",
        model_comparison=[],
        demand_low=0.0,
        demand_high=0.0,
        model_feature_importances=dict(MOVING_AVERAGE_LAG_WEIGHTS),
    )


# (name, mae, rmse, next_pred, test_preds, feature_importances)
_Candidate = tuple[str, float, float, float, "np.ndarray", dict[str, float]]


def _fit_and_select_model(
    series: np.ndarray,
    series_dates: list[date],
    X_train: np.ndarray,
    X_test: np.ndarray,
    y_train: np.ndarray,
    y_test: np.ndarray,
) -> tuple[_Candidate, list[_Candidate]]:
    """Fit MA/RF/GB candidates on the train split; return (winner, all candidates)."""
    # Heavy ML stack loads here (first ML-backed forecast on this instance;
    # cached in sys.modules afterwards). Short-series fallbacks never pay
    # this import cost.
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.metrics import mean_absolute_error, root_mean_squared_error

    n = len(series)
    ma_test_preds = X_test[:, _ROLL7_IDX]
    candidates: list[_Candidate] = [
        (
            "Moving Average (Baseline)",
            float(mean_absolute_error(y_test, ma_test_preds)),
            float(root_mean_squared_error(y_test, ma_test_preds)),
            float(series[-7:].mean()),
            ma_test_preds,
            dict(MOVING_AVERAGE_LAG_WEIGHTS),
        )
    ]
    latest_row = _feature_row(series, n, series_dates).reshape(1, -1)
    for name, params, model_cls in (
        ("Random Forest Regressor", RF_PARAMS, RandomForestRegressor),
        ("Gradient Boosting Regressor", GB_PARAMS, GradientBoostingRegressor),
    ):
        model = model_cls(**params)
        model.fit(X_train, y_train)
        test_preds = model.predict(X_test)
        importances = {
            fname: round(float(value), 4)
            for fname, value in zip(FEATURE_NAMES, model.feature_importances_, strict=True)
        }
        candidates.append(
            (
                name,
                float(mean_absolute_error(y_test, test_preds)),
                float(root_mean_squared_error(y_test, test_preds)),
                float(max(0.0, model.predict(latest_row)[0])),
                test_preds,
                importances,
            )
        )
    return min(candidates, key=lambda c: c[2]), candidates


def _build_forecast_result(
    best: _Candidate,
    candidates: list[_Candidate],
    y_test: np.ndarray,
    test_size: int,
) -> ForecastModelResult:
    """Assemble the selected forecast with its 80% empirical uncertainty band."""
    best_name, best_mae, best_rmse, best_pred, best_test_preds, best_importances = best
    comparison: list[ModelMetrics] = [
        {"model": name, "mae": round(mae, 3), "rmse": round(rmse, 3)}
        for name, mae, rmse, *_ in candidates
    ]
    predicted = round(float(best_pred), 2)
    demand_low, demand_high = _uncertainty_band(predicted, y_test - best_test_preds)
    return ForecastModelResult(
        predicted_daily_demand=predicted,
        model_name=best_name,
        mae=round(best_mae, 3),
        rmse=round(best_rmse, 3),
        confidence_note=(
            f"Validated on {test_size}-day chronological holdout "
            f"(MAE={best_mae:.2f}, RMSE={best_rmse:.2f} units/day). "
            f"80% uncertainty band: {demand_low:.2f}-{demand_high:.2f} units/day."
        ),
        model_comparison=comparison,
        demand_low=demand_low,
        demand_high=demand_high,
        model_feature_importances=best_importances,
    )


def _forecast_daily_demand_uncached(
    daily_quantities: list[int],
    end_date: date | None = None,
    censored: list[bool] | None = None,
) -> ForecastModelResult:
    """
    Train/select on a chronological 80/20 holdout (no shuffling).

    Returns the lowest-RMSE candidate among 7-day MA, Random Forest, and
    Gradient Boosting with its real feature importances and an 80% residual
    band; falls back to Moving Average below ML_MIN_SERIES observations.
    """
    import numpy as np

    if not daily_quantities:
        return _empty_history_result()
    series = np.asarray(daily_quantities, dtype=float)
    n = len(series)
    if n < ML_MIN_SERIES:
        return _fallback_result(
            series,
            f"Insufficient historical data for ML training ({n} days < {ML_MIN_SERIES} required); "
            "using transparent Moving Average baseline.",
            [{"model": "Moving Average (Baseline)", "mae": None, "rmse": None}],
        )
    series_dates = _series_dates(n, end_date)
    X, y = _build_lag_features(series, series_dates, censored)
    if len(X) < 6:
        return _fallback_result(
            series,
            "Insufficient lagged samples after feature construction; using Moving Average baseline.",
            [{"model": "Moving Average (Baseline)", "mae": None, "rmse": None}],
        )
    # Time-based chronological split (80% train, 20% test) - NO random shuffling
    split_idx = max(4, int(len(X) * 0.8))
    X_train, X_test = X[:split_idx], X[split_idx:]
    y_train, y_test = y[:split_idx], y[split_idx:]
    if len(X_test) == 0:
        return _fallback_result(series, "Test split empty; using Moving Average baseline.", [])
    best, candidates = _fit_and_select_model(series, series_dates, X_train, X_test, y_train, y_test)
    return _build_forecast_result(best, candidates, y_test, len(X_test))
