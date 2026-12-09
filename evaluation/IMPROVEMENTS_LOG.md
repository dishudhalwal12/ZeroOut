# ZeroOut — Improvements Log

**Date:** 2026-12-05  
**Branch:** `main`

---

## 1. Inventory & FEFO Batch Reconciliation (Critical Data Integrity Fix)
- **Files Modified**: `backend/app/api/inventory.py`
- **What Changed**:
  - `record_consumption` now deducts `quantity_consumed` from non-expired `MedicineBatch` records in FEFO order (`expiry_date ASC`) alongside `Inventory.total_quantity`.
  - `update_inventory` reconciles `total_quantity` adjustments with `MedicineBatch` records (adding to latest non-expired batch / creating an `ADJ-*` batch on increase, or deducting in FEFO order on decrease).
- **Why**: Prevents `get_usable_stock` (which sums non-expired batch quantities) from becoming out of sync with `Inventory.total_quantity`.
- **Verification**: `test_inventory_batch_reconciliation_and_transfer_guards` PASSED.

## 2. Production Security & Concurrency Hardening
- **Files Modified**: `backend/app/main.py`, `backend/app/services/transfer_service.py`
- **What Changed**:
  - Wired `TrustedHostMiddleware` in `main.py` when `ENVIRONMENT == "production"` using `settings.trusted_hosts_list`.
  - Added `.with_for_update()` row locking on `Transfer` and `MedicineBatch` in `approve_transfer`.
- **Why**: Protects against Host header injection in production and prevents concurrent duplicate transfer approvals on PostgreSQL.
- **Verification**: `test_security_auth_and_rbac` and `test_end_to_end_redistribution_and_procurement_workflow` PASSED.

## 3. Demo Reset & Startup Prediction Warmup
- **Files Modified**: `backend/app/api/reports.py`, `backend/app/ml/forecasting.py`
- **What Changed**:
  - `reset_demo_data` now runs `run_predictions(db)` immediately after `seed_database(db, force_reset=True)`.
  - Tuned `RandomForestRegressor` and `GradientBoostingRegressor` to `n_estimators=20` for faster execution.
- **Why**: Prevents dashboard timeout after demo resets and cuts full-network prediction runtime by ~63% (150s -> 55s in full test suite).
- **Verification**: `python -m pytest -v` (10/10 passed in 55.25s).

## 4. ML 3-Model Comparison Endpoint
- **Files Modified**: `backend/app/api/predictions.py`
- **What Changed**: Added `GET /api/predictions/{prediction_id}/compare` returning chronological holdout `MAE` and `RMSE` for Moving Average, Random Forest Regressor, and Gradient Boosting Regressor.
- **Why**: Enables full model transparency for judges and administrators.
- **Verification**: `test_health_and_prediction_model_comparison` PASSED.

## 5. Frontend UI/UX & Bundle Code Splitting
- **Files Modified**: `frontend/src/pages/ExpiryPage.tsx`, `frontend/src/pages/SimulationPage.tsx`, `frontend/src/App.tsx`
- **What Changed**:
  - Added **Add Batch** form to `ExpiryPage.tsx`.
  - Added **Shift Batch Expiry Dates (days)** control to `SimulationPage.tsx`.
  - Converted all 15 page imports in `App.tsx` to `React.lazy` + `Suspense`.
- **Why**: Completes missing operational controls and reduces main JS bundle from `850.30 kB` to `349.12 kB` (`110.93 kB` gzipped) with zero Vite chunk warnings.
- **Verification**: `npm test` (3/3 passed) and `npm run build` (`tsc && vite build`, exit code 0).

## 6. Bounded Background Prediction Warmup (Render Startup Fix)
- **Files Changed**: `backend/app/services/prediction_worker.py` (new), `backend/app/main.py`, `backend/app/api/dashboard.py`, `backend/app/api/predictions.py`, `backend/tests/test_prediction_worker.py` (new)
- **What Changed**: Replaced synchronous `run_predictions(db)` in `lifespan` and `dashboard_summary` with a bounded single-thread `PredictionBackgroundWorker` that opens/closes its own `SessionLocal()`, prevents duplicate concurrent jobs, retries transient failures up to 2 times, exposes `GET /api/predictions/status`, and shuts down cleanly.
- **Verification**: `lifespan` ready time reduced from `18.12s` to `1.22s` on empty DB; `17/17` Pytest and `7/7` Vitest tests passed.
