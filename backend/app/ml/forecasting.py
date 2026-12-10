"""Demand forecasting: Moving Average baseline vs Random Forest vs Gradient Boosting.

Model card (see also README "Model Card & Backtest"):
  * Features (19): lags 1/2/3/7/14/21, rolling mean/std (7d/14d/28d),
    momentum (7d vs 14d, 7d vs 28d), outbreak-acceleration (weekly-mean
    second difference), cyclical sin/cos of day-of-week and day-of-year,
    and trend index. Calendar features use the series end date
    (``end_date`` param, default today). Stockout-censored target days
    (dispensed capped by zero stock) are excluded from training rows.
  * Random Forest: n_estimators=50, max_depth=4, min_samples_leaf=2,
    random_state=42. Small/depth-bounded trees keep per-pair training fast
    and reproducible on CPU while capturing nonlinear lag interactions.
  * Gradient Boosting: n_estimators=50, max_depth=3, learning_rate=0.1,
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
from datetime import date, timedelta
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple, TypedDict

if TYPE_CHECKING:
    import numpy as np

FEATURE_NAMES: Tuple[str, ...] = (
    "lag_1",
    "lag_2",
    "lag_3",
    "lag_7",
    "lag_14",
    "lag_21",
    "roll7_mean",
    "roll14_mean",
    "roll28_mean",
    "roll7_std",
    "roll14_std",
    "momentum_7",
    "momentum_28",
    "dow_sin",
    "dow_cos",
    "doy_sin",
    "doy_cos",
    "outbreak_accel",
    "trend_index",
)
_ROLL7_IDX = FEATURE_NAMES.index("roll7_mean")
# First target index with complete lag/rolling windows.
_FEATURE_WARMUP = 28
# Minimum series length for ML training (warmup + a usable holdout).
ML_MIN_SERIES = 35

RF_PARAMS: Dict[str, object] = {
    "n_estimators": 50,
    "max_depth": 4,
    "min_samples_leaf": 2,
    "random_state": 42,
    # Pinned for byte-identical results across runs/CPUs (tree order fixed).
    "n_jobs": 1,
}
# GradientBoostingRegressor is single-threaded by construction in
# scikit-learn (no n_jobs parameter); random_state=42 pins its determinism.
GB_PARAMS: Dict[str, object] = {
    "n_estimators": 50,
    "max_depth": 3,
    "learning_rate": 0.1,
    "subsample": 0.9,
    "random_state": 42,
}

# Explicit lag weights attributed to the Moving Average fallback: the
# forecast is the mean of the last 7 days, so the roll7_mean feature
# carries all of the weight.
MOVING_AVERAGE_LAG_WEIGHTS: Dict[str, float] = {name: 0.0 for name in FEATURE_NAMES} | {
    "roll7_mean": 1.0
}


class ModelMetrics(TypedDict):
    model: str
    mae: Optional[float]
    rmse: Optional[float]


@dataclass(frozen=True)
class ForecastModelResult:
    predicted_daily_demand: float
    model_name: str
    mae: Optional[float]
    rmse: Optional[float]
    confidence_note: str
    model_comparison: List[ModelMetrics]
    demand_low: float = 0.0
    demand_high: float = 0.0
    model_feature_importances: Dict[str, float] = field(default_factory=dict)


def _uncertainty_band(prediction: float, residuals: np.ndarray) -> Tuple[float, float]:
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
_forecast_cache: "OrderedDict[str, ForecastModelResult]" = OrderedDict()


def forecast_cache_key(
    daily_quantities: List[int],
    medicine_id: Optional[int] = None,
    facility_id: Optional[int] = None,
    end_date: Optional[date] = None,
    censored: Optional[List[bool]] = None,
) -> str:
    censor_sig = "".join("1" if c else "0" for c in censored) if censored else ""
    end_sig = end_date.isoformat() if end_date else ""
    payload = f"{facility_id}|{medicine_id}|{end_sig}|{censor_sig}|{','.join(str(int(q)) for q in daily_quantities)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clear_forecast_cache() -> None:
    _forecast_cache.clear()


def _series_dates(n: int, end_date: Optional[date] = None) -> List[date]:
    """Consecutive daily dates ending at end_date (default: today)."""
    end = end_date or date.today()
    return [end - timedelta(days=n - 1 - i) for i in range(n)]


def _feature_row(y: np.ndarray, idx: int, dates: List[date]) -> np.ndarray:
    """Feature vector for target day ``idx`` (idx == len(y) for next-day)."""
    import numpy as np

    def window(end: int, size: int) -> np.ndarray:
        return y[max(0, end - size) : end]

    def wmean(end: int, size: int) -> float:
        w = window(end, size)
        return float(w.mean()) if len(w) else 0.0

    def wstd(end: int, size: int) -> float:
        w = window(end, size)
        return float(w.std()) if len(w) else 0.0

    roll7 = wmean(idx, 7)
    roll14 = wmean(idx, 14)
    momentum_7 = roll7 - wmean(idx - 7, 7)
    outbreak_accel = momentum_7 - (wmean(idx - 7, 7) - wmean(idx - 14, 7))
    if idx < len(dates):
        target_date = dates[idx]
    elif dates:
        target_date = dates[-1] + timedelta(days=idx - len(dates) + 1)
    else:
        target_date = date.today()
    dow = target_date.weekday()
    doy = target_date.timetuple().tm_yday
    return np.array(
        [
            y[idx - 1],
            y[idx - 2],
            y[idx - 3],
            y[idx - 7],
            y[idx - 14],
            y[idx - 21],
            roll7,
            roll14,
            wmean(idx, 28),
            wstd(idx, 7),
            wstd(idx, 14),
            momentum_7,
            roll7 - wmean(idx, 28),
            np.sin(2 * np.pi * dow / 7.0),
            np.cos(2 * np.pi * dow / 7.0),
            np.sin(2 * np.pi * doy / 365.0),
            np.cos(2 * np.pi * doy / 365.0),
            outbreak_accel,
            float(idx),
        ],
        dtype=float,
    )


def _build_lag_features(
    y: np.ndarray,
    dates: Optional[List[date]] = None,
    censored: Optional[List[bool]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Lag/calendar feature matrix (vectorized). Training rows whose target
    day was stockout-censored are excluded when ``censored`` flags are given."""
    import numpy as np

    n = len(y)
    if n <= _FEATURE_WARMUP:
        return np.empty((0, len(FEATURE_NAMES)), dtype=float), np.empty(0, dtype=float)
    all_dates = dates if dates is not None and len(dates) == n else _series_dates(n)

    csum = np.concatenate(([0.0], np.cumsum(y)))
    csq = np.concatenate(([0.0], np.cumsum(y * y)))

    def roll_mean(size: int) -> np.ndarray:
        out = np.zeros(n, dtype=float)
        if n >= size:
            out[size:] = (csum[size:n] - csum[: n - size]) / size
            out[:size] = csum[1 : size + 1] / np.arange(1, size + 1)
        return out

    def roll_std(size: int) -> np.ndarray:
        means = roll_mean(size)
        out = np.zeros(n, dtype=float)
        idx = np.arange(size, n)
        if len(idx):
            window_sq = (csq[idx] - csq[idx - size]) / size
            out[size:] = np.sqrt(np.maximum(0.0, window_sq - means[size:] ** 2))
        return out

    roll7 = roll_mean(7)
    roll14 = roll_mean(14)
    roll28 = roll_mean(28)
    momentum_7 = np.zeros(n, dtype=float)
    momentum_7[7:] = roll7[7:] - roll7[:-7]
    accel = np.zeros(n, dtype=float)
    accel[14:] = momentum_7[14:] - momentum_7[7:-7]
    dow = np.array([d.weekday() for d in all_dates], dtype=float)
    doy = np.array([d.timetuple().tm_yday for d in all_dates], dtype=float)

    idx = np.arange(_FEATURE_WARMUP, n)
    X = np.column_stack(
        (
            y[idx - 1],
            y[idx - 2],
            y[idx - 3],
            y[idx - 7],
            y[idx - 14],
            y[idx - 21],
            roll7[idx],
            roll14[idx],
            roll28[idx],
            roll_std(7)[idx],
            roll_std(14)[idx],
            momentum_7[idx],
            roll7[idx] - roll28[idx],
            np.sin(2 * np.pi * dow[idx] / 7.0),
            np.cos(2 * np.pi * dow[idx] / 7.0),
            np.sin(2 * np.pi * doy[idx] / 365.0),
            np.cos(2 * np.pi * doy[idx] / 365.0),
            accel[idx],
            idx.astype(float),
        )
    )
    targets = y[idx]
    if censored is not None:
        keep = np.array([not (idx_i < len(censored) and censored[idx_i]) for idx_i in idx])
        X = X[keep]
        targets = targets[keep]
    if len(X) == 0:
        return np.empty((0, len(FEATURE_NAMES)), dtype=float), np.empty(0, dtype=float)
    return X, targets

def forecast_daily_demand(
    daily_quantities: List[int],
    medicine_id: Optional[int] = None,
    facility_id: Optional[int] = None,
    end_date: Optional[date] = None,
    censored: Optional[List[bool]] = None,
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
    series: np.ndarray, note: str, comparison: List[ModelMetrics]
) -> ForecastModelResult:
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


def _forecast_daily_demand_uncached(
    daily_quantities: List[int],
    end_date: Optional[date] = None,
    censored: Optional[List[bool]] = None,
) -> ForecastModelResult:
    import numpy as np

    if not daily_quantities:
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
        return _fallback_result(
            series,
            "Test split empty; using Moving Average baseline.",
            [],
        )

    # Heavy ML stack loads here (first ML-backed forecast on this instance;
    # cached in sys.modules afterwards). Short-series fallbacks above never
    # pay this import cost.
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.metrics import mean_absolute_error, root_mean_squared_error

    # 1. Moving Average Baseline evaluation on test set (using roll_7 feature)
    ma_test_preds = X_test[:, _ROLL7_IDX]
    ma_mae = float(mean_absolute_error(y_test, ma_test_preds))
    ma_rmse = float(root_mean_squared_error(y_test, ma_test_preds))

    roll_7_last = float(series[-7:].mean())
    # (name, mae, rmse, next_pred, test_preds, feature_importances)
    candidates: List[Tuple[str, float, float, float, np.ndarray, Dict[str, float]]] = [
        ("Moving Average (Baseline)", ma_mae, ma_rmse, roll_7_last, ma_test_preds, dict(MOVING_AVERAGE_LAG_WEIGHTS))
    ]

    # Latest feature row for next-day prediction
    latest_row = _feature_row(series, n, series_dates).reshape(1, -1)

    # 2. Random Forest Regressor
    rf = RandomForestRegressor(**RF_PARAMS)
    rf.fit(X_train, y_train)
    rf_test_preds = rf.predict(X_test)
    rf_mae = float(mean_absolute_error(y_test, rf_test_preds))
    rf_rmse = float(root_mean_squared_error(y_test, rf_test_preds))
    rf_next = float(max(0.0, rf.predict(latest_row)[0]))
    rf_importances = {
        name: round(float(value), 4) for name, value in zip(FEATURE_NAMES, rf.feature_importances_)
    }
    candidates.append(("Random Forest Regressor", rf_mae, rf_rmse, rf_next, rf_test_preds, rf_importances))

    # 3. Gradient Boosting Regressor
    gb = GradientBoostingRegressor(**GB_PARAMS)
    gb.fit(X_train, y_train)
    gb_test_preds = gb.predict(X_test)
    gb_mae = float(mean_absolute_error(y_test, gb_test_preds))
    gb_rmse = float(root_mean_squared_error(y_test, gb_test_preds))
    gb_next = float(max(0.0, gb.predict(latest_row)[0]))
    gb_importances = {
        name: round(float(value), 4) for name, value in zip(FEATURE_NAMES, gb.feature_importances_)
    }
    candidates.append(("Gradient Boosting Regressor", gb_mae, gb_rmse, gb_next, gb_test_preds, gb_importances))

    # Select best model by lowest validation RMSE
    best_name, best_mae, best_rmse, best_pred, best_test_preds, best_importances = min(
        candidates, key=lambda c: c[2]
    )

    comparison: List[ModelMetrics] = [
        {"model": name, "mae": round(mae, 3), "rmse": round(rmse, 3)}
        for name, mae, rmse, *_ in candidates
    ]

    predicted = round(float(best_pred), 2)
    residuals = y_test - best_test_preds
    demand_low, demand_high = _uncertainty_band(predicted, residuals)

    return ForecastModelResult(
        predicted_daily_demand=predicted,
        model_name=best_name,
        mae=round(best_mae, 3),
        rmse=round(best_rmse, 3),
        confidence_note=(
            f"Validated on {len(X_test)}-day chronological holdout "
            f"(MAE={best_mae:.2f}, RMSE={best_rmse:.2f} units/day). "
            f"80% uncertainty band: {demand_low:.2f}-{demand_high:.2f} units/day."
        ),
        model_comparison=comparison,
        demand_low=demand_low,
        demand_high=demand_high,
        model_feature_importances=best_importances,
    )
