"""Lag/calendar feature engineering for demand forecasting.

Split from ``app.ml.forecasting`` (which keeps model selection, the
bounded forecast cache, and the public ``forecast_daily_demand`` API):
this module builds the 19-feature lag/rolling/calendar matrix shared by
training rows and the next-day prediction row. All functions are pure
(no I/O, no DB); numpy is imported lazily inside them so importing the
FastAPI app never pays the numpy/scikit-learn cost on cold starts.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

DAYS_PER_WEEK = 7.0
DAYS_PER_YEAR = 365.0

if TYPE_CHECKING:
    import numpy as np

FEATURE_NAMES: tuple[str, ...] = (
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

# First target index with complete lag/rolling windows.
_FEATURE_WARMUP = 28


def _series_dates(n: int, end_date: date | None = None) -> list[date]:
    """Consecutive daily dates ending at end_date (default: today)."""
    end = end_date or date.today()
    return [end - timedelta(days=n - 1 - i) for i in range(n)]


def _feature_row(y: np.ndarray, idx: int, dates: list[date]) -> np.ndarray:
    """Feature vector for target day ``idx`` (idx == len(y) for next-day)."""
    import numpy as np

    def window(end: int, size: int) -> np.ndarray:
        """Trailing slice y[end-size:end] (shorter at the series start)."""
        return y[max(0, end - size) : end]

    def wmean(end: int, size: int) -> float:
        """Mean of window(end, size), or 0.0 for an empty window."""
        w = window(end, size)
        return float(w.mean()) if len(w) else 0.0

    def wstd(end: int, size: int) -> float:
        """Population std of window(end, size), or 0.0 for an empty window."""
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
            np.sin(2 * np.pi * dow / DAYS_PER_WEEK),
            np.cos(2 * np.pi * dow / DAYS_PER_WEEK),
            np.sin(2 * np.pi * doy / DAYS_PER_YEAR),
            np.cos(2 * np.pi * doy / DAYS_PER_YEAR),
            outbreak_accel,
            float(idx),
        ],
        dtype=float,
    )


def _rolling_mean(csum: np.ndarray, n: int, size: int) -> np.ndarray:
    """Rolling mean ending at each index via cumulative sums (partial windows at the head)."""
    import numpy as np

    out = np.zeros(n, dtype=float)
    if n >= size:
        out[size:] = (csum[size:n] - csum[: n - size]) / size
        out[:size] = csum[1 : size + 1] / np.arange(1, size + 1)
    return out


def _rolling_std(csq: np.ndarray, n: int, size: int, means: np.ndarray) -> np.ndarray:
    """Rolling population std from cumulative sums of squares around the rolling mean."""
    import numpy as np

    out = np.zeros(n, dtype=float)
    idx = np.arange(size, n)
    if len(idx):
        window_sq = (csq[idx] - csq[idx - size]) / size
        out[size:] = np.sqrt(np.maximum(0.0, window_sq - means[size:] ** 2))
    return out


def _build_lag_features(
    y: np.ndarray,
    dates: list[date] | None = None,
    censored: list[bool] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Lag/calendar feature matrix (vectorized). Training rows whose target
    day was stockout-censored are excluded when ``censored`` flags are given."""
    import numpy as np

    n = len(y)
    if n <= _FEATURE_WARMUP:
        return np.empty((0, len(FEATURE_NAMES)), dtype=float), np.empty(0, dtype=float)
    all_dates = dates if dates is not None and len(dates) == n else _series_dates(n)

    csum = np.concatenate(([0.0], np.cumsum(y)))
    csq = np.concatenate(([0.0], np.cumsum(y * y)))
    roll7 = _rolling_mean(csum, n, 7)
    roll14 = _rolling_mean(csum, n, 14)
    roll28 = _rolling_mean(csum, n, 28)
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
            _rolling_std(csq, n, 7, roll7)[idx],
            _rolling_std(csq, n, 14, roll14)[idx],
            momentum_7[idx],
            roll7[idx] - roll28[idx],
            np.sin(2 * np.pi * dow[idx] / DAYS_PER_WEEK),
            np.cos(2 * np.pi * dow[idx] / DAYS_PER_WEEK),
            np.sin(2 * np.pi * doy[idx] / DAYS_PER_YEAR),
            np.cos(2 * np.pi * doy[idx] / DAYS_PER_YEAR),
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
