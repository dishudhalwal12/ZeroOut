"""Chronological holdout backtest gate for the forecasting strategy.

Seeds a deterministic temp database (seed=42), then for every seeded
facility-medicine pair evaluates one-step-ahead forecasts at multiple
chronological origins (70%/80%/90% of each series):

- selected strategy: forecast_daily_demand() (MA vs RF vs GB internal
  selection on lag/calendar features; censored targets excluded)
- baseline: 7-day moving average of the history before the origin

Prints exact per-model internal holdout MAE/RMSE aggregates, external
one-step MAE/RMSE for the selected strategy vs the 7-day MA baseline,
and per-pair win counts. Exits 1 if the selected strategy does not beat
the 7-day moving average on aggregate external RMSE.

Usage (from backend/):  python scripts/backtest_gate.py [--origins 0.7,0.8,0.9]
"""

import math
import os
import sys
import tempfile
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "backtest-gate-only-secret-key-0123456789abcdef!")
os.environ.setdefault("DEMO_SEED_PASSWORD", "BacktestGate!26")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.ml.forecasting import forecast_daily_demand  # noqa: E402
from app.models import ConsumptionHistory, Inventory  # noqa: E402
from app.utils.seed import seed_database  # noqa: E402


def main() -> int:
    origins = [0.7, 0.8, 0.9]
    for arg in sys.argv[1:]:
        if arg.startswith("--origins="):
            origins = [float(x) for x in arg.split("=", 1)[1].split(",") if x.strip()]

    fd, db_path = tempfile.mkstemp(suffix=".db", prefix="zeroout-backtest-")
    os.close(fd)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        db = SessionLocal()
        try:
            seed_database(db, force_reset=False)
            pairs = db.query(Inventory.facility_id, Inventory.medicine_id).all()
            series_by_pair = {}
            for fac_id, med_id in pairs:
                rows = (
                    db.query(
                        ConsumptionHistory.quantity_consumed,
                        ConsumptionHistory.consumption_date,
                        ConsumptionHistory.stockout_censored,
                    )
                    .filter(
                        ConsumptionHistory.facility_id == fac_id,
                        ConsumptionHistory.medicine_id == med_id,
                    )
                    .order_by(ConsumptionHistory.consumption_date.asc())
                    .all()
                )
                series_by_pair[(fac_id, med_id)] = (
                    [int(r[0]) for r in rows],
                    [r[1] for r in rows],
                    [bool(r[2]) for r in rows],
                )
        finally:
            db.close()

        sel_sq = ma_sq = 0.0
        sel_abs = ma_abs = 0.0
        n_eval = 0
        n_censored_skipped = 0
        pair_wins = 0
        pair_total = 0
        internal: dict[str, list[tuple[float, float]]] = defaultdict(list)

        for (fac_id, med_id), (qty, dates, censored) in sorted(series_by_pair.items()):
            pair_sel_sq: list[float] = []
            pair_ma_sq: list[float] = []
            for frac in origins:
                cut = int(len(qty) * frac)
                if cut < 35 or cut >= len(qty):
                    continue
                if censored[cut]:
                    n_censored_skipped += 1
                    continue
                history = qty[:cut]
                result = forecast_daily_demand(
                    history,
                    medicine_id=med_id,
                    facility_id=fac_id,
                    end_date=dates[cut - 1],
                    censored=censored[:cut],
                )
                for m in result.model_comparison:
                    if m["mae"] is not None and m["rmse"] is not None:
                        internal[m["model"]].append((float(m["mae"]), float(m["rmse"])))
                actual = float(qty[cut])
                ma_pred = sum(history[-7:]) / 7.0
                sel_err = result.predicted_daily_demand - actual
                ma_err = ma_pred - actual
                sel_sq += sel_err**2
                ma_sq += ma_err**2
                sel_abs += abs(sel_err)
                ma_abs += abs(ma_err)
                pair_sel_sq.append(sel_err**2)
                pair_ma_sq.append(ma_err**2)
                n_eval += 1
            if pair_sel_sq:
                pair_total += 1
                if math.sqrt(sum(pair_sel_sq) / len(pair_sel_sq)) < math.sqrt(
                    sum(pair_ma_sq) / len(pair_ma_sq)
                ):
                    pair_wins += 1

        if n_eval == 0:
            print("BACKTEST GATE: no evaluable origins (all series too short/censored)")
            return 1

        sel_rmse = math.sqrt(sel_sq / n_eval)
        ma_rmse = math.sqrt(ma_sq / n_eval)
        print(f"pairs_evaluated={pair_total} origins_evaluated={n_eval} censored_targets_skipped={n_censored_skipped}")
        for model in sorted(internal):
            vals = internal[model]
            mae = sum(v[0] for v in vals) / len(vals)
            rmse = sum(v[1] for v in vals) / len(vals)
            print(f"internal_holdout {model}: n={len(vals)} mae={mae:.4f} rmse={rmse:.4f}")
        print(f"external_one_step selected: mae={sel_abs / n_eval:.4f} rmse={sel_rmse:.4f}")
        print(f"external_one_step moving_average_7d: mae={ma_abs / n_eval:.4f} rmse={ma_rmse:.4f}")
        print(f"pair_wins selected={pair_wins}/{pair_total}")
        if sel_rmse < ma_rmse:
            print(f"BACKTEST GATE PASSED: selected rmse {sel_rmse:.4f} < moving-average rmse {ma_rmse:.4f}")
            return 0
        print(f"BACKTEST GATE FAILED: selected rmse {sel_rmse:.4f} >= moving-average rmse {ma_rmse:.4f}")
        return 1
    finally:
        engine.dispose()
        if os.path.exists(db_path):
            os.remove(db_path)


if __name__ == "__main__":
    raise SystemExit(main())
