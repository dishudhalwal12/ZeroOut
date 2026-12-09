from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error


@dataclass
class ForecastModelResult:
    predicted_daily_demand: float
    model_name: str
    mae: Optional[float]
    rmse: Optional[float]
    confidence_note: str
    model_comparison: List[Dict[str, Optional[float]]]


def _build_lag_features(y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    n = len(y)
    if n <= 14:
        return np.empty((0, 6), dtype=float), np.empty(0, dtype=float)
    csum = np.empty(n + 1, dtype=float)
    csum[0] = 0.0
    np.cumsum(y, out=csum[1:])
    idx = np.arange(14, n)
    X = np.column_stack(
        (
            y[idx - 1],
            y[idx - 3],
            y[idx - 7],
            (csum[idx] - csum[idx - 7]) / 7.0,
            (csum[idx] - csum[idx - 14]) / 14.0,
            idx.astype(float),
        )
    )
    return X, y[idx]


def forecast_daily_demand(daily_quantities: List[int]) -> ForecastModelResult:
    """
    Forecast next-period average daily demand using chronological train/test split.
    Compares:
      1. Moving Average (7-day baseline)
      2. Random Forest Regressor
      3. Gradient Boosting Regressor
    Falls back to transparent Moving Average when < 21 observations exist.
    """
    if not daily_quantities:
        return ForecastModelResult(
            predicted_daily_demand=0.0,
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="No consumption history available; demand estimated as 0.0 units/day.",
            model_comparison=[],
        )

    series = np.asarray(daily_quantities, dtype=float)
    n = len(series)
    # The documented Moving Average baseline is a 7-day window everywhere.
    ma_pred = float(max(0.0, series[-min(7, n):].mean()))

    if n < 21:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note=(
                f"Insufficient historical data for ML training ({n} days < 21 required); "
                "using transparent Moving Average baseline."
            ),
            model_comparison=[
                {"model": "Moving Average (Baseline)", "mae": None, "rmse": None}
            ],
        )

    X, y = _build_lag_features(series)
    if len(X) < 6:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="Insufficient lagged samples after feature construction; using Moving Average baseline.",
            model_comparison=[
                {"model": "Moving Average (Baseline)", "mae": None, "rmse": None}
            ],
        )

    # Time-based chronological split (80% train, 20% test) - NO random shuffling
    split_idx = max(4, int(len(X) * 0.8))
    X_train, X_test = X[:split_idx], X[split_idx:]
    y_train, y_test = y[:split_idx], y[split_idx:]

    if len(X_test) == 0:
        return ForecastModelResult(
            predicted_daily_demand=round(ma_pred, 2),
            model_name="Moving Average (Baseline)",
            mae=None,
            rmse=None,
            confidence_note="Test split empty; using Moving Average baseline.",
            model_comparison=[],
        )

    # 1. Moving Average Baseline evaluation on test set (using roll_7 feature at col 3)
    ma_test_preds = X_test[:, 3]
    ma_mae = float(mean_absolute_error(y_test, ma_test_preds))
    ma_rmse = float(root_mean_squared_error(y_test, ma_test_preds))

    roll_7_last = float(series[-7:].mean())
    candidates: List[Tuple[str, float, float, float]] = [
        ("Moving Average (Baseline)", ma_mae, ma_rmse, roll_7_last)
    ]

    # Latest feature row for next-day prediction
    latest_row = np.array(
        [[
            float(series[-1]),
            float(series[-3]),
            float(series[-7]),
            roll_7_last,
            float(series[-14:].mean()),
            float(n),
        ]],
        dtype=float,
    )

    # 2. Random Forest Regressor
    rf = RandomForestRegressor(n_estimators=10, max_depth=4, random_state=42)
    rf.fit(X_train, y_train)
    rf_test_preds = rf.predict(X_test)
    rf_mae = float(mean_absolute_error(y_test, rf_test_preds))
    rf_rmse = float(root_mean_squared_error(y_test, rf_test_preds))
    rf_next = float(max(0.0, rf.predict(latest_row)[0]))
    candidates.append(("Random Forest Regressor", rf_mae, rf_rmse, rf_next))

    # 3. Gradient Boosting Regressor
    gb = GradientBoostingRegressor(n_estimators=10, max_depth=3, learning_rate=0.1, random_state=42)
    gb.fit(X_train, y_train)
    gb_test_preds = gb.predict(X_test)
    gb_mae = float(mean_absolute_error(y_test, gb_test_preds))
    gb_rmse = float(root_mean_squared_error(y_test, gb_test_preds))
    gb_next = float(max(0.0, gb.predict(latest_row)[0]))
    candidates.append(("Gradient Boosting Regressor", gb_mae, gb_rmse, gb_next))

    # Select best model by lowest validation RMSE
    best_name, best_mae, best_rmse, best_pred = min(candidates, key=lambda c: c[2])

    comparison = [
        {"model": name, "mae": round(mae, 3), "rmse": round(rmse, 3)}
        for name, mae, rmse, _ in candidates
    ]

    return ForecastModelResult(
        predicted_daily_demand=round(best_pred, 2),
        model_name=best_name,
        mae=round(best_mae, 3),
        rmse=round(best_rmse, 3),
        confidence_note=(
            f"Validated on {len(X_test)}-day chronological holdout "
            f"(MAE={best_mae:.2f}, RMSE={best_rmse:.2f} units/day)."
        ),
        model_comparison=comparison,
    )
