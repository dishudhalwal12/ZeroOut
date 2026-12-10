# Efficiency & Performance

Measured on this repository. Numbers in this document were produced by the commands
shown next to them — no estimates are copied from elsewhere.

---

## 1. Decision Algorithms

### Stockout projection — O(h)
`stockout.py::project_stockout_date` walks a bounded horizon (default 180 days) and
aggregates incoming purchase orders into a `dict` **before** the walk, so the inner loop
is a single hash lookup:

```
O(H + P)   H = horizon days (≤180), P = incoming POs
```

### FEFO expiry projection — O(B log B)
`expiry.py::analyze_fefo_batches` sorts batches by expiry once (`O(B log B)`) and then
simulates cumulative consumption in a single pass (`O(B)`). `quantity_at_risk` and
`recommended_action` are derived in the same pass — no second scan.

### Redistribution MIP — O(E) constraints
`algorithms/_solver.py` (via `optimization.py::_ortools_allocate`) builds the CBC model on the **eligible edge list** `E` (donor batch ×
receiver pairs). A previous implementation rebuilt each facility's variable list by
scanning the whole edge list inside the facility loop (**O(F·D·E)**). Edges are now
indexed once into `edges_by_donor` / `edges_by_receiver`:

```
O(E) constraint construction   (was O(F·D·E))
```

The facility-surplus constraint uses the **conservative minimum** eligible surplus
across a facility's batches, which prevents over-allocation when batch metadata is
inconsistent.

### Solver resilience
The CBC solver is hard-bounded: `solver.SetTimeLimit(5000)` (5 s) plus an explicit
`MAX_SOLVER_EDGES = 2000` guard — instances with more candidate edges skip OR-Tools
entirely. If CBC is unavailable, returns `None`, times out, or returns anything other
than `OPTIMAL`/`FEASIBLE` (e.g. `INFEASIBLE`), the engine falls back to a deterministic
**FEFO-then-distance** greedy plan. Oversized instances therefore still produce a plan
instead of stalling a request (proof: `tests/test_forecast_uncertainty.py::test_oversized_instance_falls_back_to_fefo_allocator`).

Proof: `tests/test_algorithm_edge_cases.py::test_redistribution_fallback_when_ortools_reports_infeasible`
and `::test_redistribution_fallback_when_ortools_unavailable`.

### ML forecasting cost
`ml/forecasting.py` selects among three candidates (7-day moving average, Random
Forest, Gradient Boosting) using a chronological 80/20 holdout. Measured cost per
facility-medicine pair with 60 days of history:

```
60-day series, RF(16 trees, n_jobs=1)/GB(20) cold, cache cleared   →   7.20 ms / pair (2563.2 ms / 356 pairs, measured final smoke run)
extrapolated worst case for the seeded 356 pairs          →   ≈ 2.56 s (background worker)
repeat with unchanged history (SHA-256 cache hit)          →   ~0 ms (no retraining)
```

Forecasts are cached by a SHA-256 hash of `(facility_id, medicine_id, consumption_series)`
(`ml/forecasting.py::forecast_cache_key`), so unchanged histories never redundantly
retrain RF+GB. `POST /api/predictions/run` dispatches asynchronously (202 + `job_id`,
polled via `GET /api/predictions/status` against the DB-persisted `prediction_jobs` row (200 inline-completed on Vercel, 202 queued locally). Serverless latency, measured: app import 1.2 s → 0.34 s after lazy-loading numpy/scikit-learn/OR-Tools (local fresh processes); in-process smoke (`scripts/smoke_bench.py`) `/health` 2.2 ms warm and cold-cache full-network refresh 2563.2 ms for 356 pairs; warm production API calls measured 0.24–0.41 s during deployment verification. No keep-warm ping is used — job status is DB-persisted, so a cold instance simply wakes on the next request (first-hit cost is the import + DB wake, not lost work).

Forecasting runs in a bounded background worker at startup
(`services/prediction_worker.py`) so the first HTTP request is never blocked by model
training.

## 2. Database Access

| Pattern | Implementation |
|---|---|
| N+1 elimination | Bulk maps in `services/_common.py` (`get_usable_stock_map`, one grouped aggregate query) and `utils/queries.py` (facility/medicine maps) |
| Eager loading | `joinedload` on every relationship serialized in a list response |
| Aggregate SQL | `func.sum` / `func.count` / `case()` instead of Python-side aggregation for dashboard KPIs |
| Expiry projection cache | **Version-keyed** in-memory cache keyed by `(facility_scope, data_version)` (no wall-clock TTL); `data_version` increments atomically under a lock on invalidation from batch/inventory CRUD, every transfer step, PO receipt, `run_predictions` (demand inputs changed), facility/medicine update-or-delete, and demo reseed (`services/expiry_service.py`) |
| Bounded list endpoints | `GET /api/batches`, `/api/inventory`, `/api/transfers`, `/api/procurement/recommendations`, `/api/redistribution/recommendations`, `/api/suppliers`, `/api/purchase-orders`, `/api/users`, `/api/medicines` and `/api/facilities` accept `limit` (default 200, max 1000) + `offset` (default 0); `GET /api/predictions` accepts `limit` (default 500, max 2000) + `offset` (default 0); the UI requests `?limit=1000` where completeness matters |
| Dashboard aggregates | Summary KPIs use grouped `GROUP BY` queries (risk level, recommendation type/status, transfer status) instead of sequential single-status `COUNT(*)` queries (`dashboard.py`) |

### Expiry overview caching

```
backend/app/services/expiry_service.py
  _expiry_overview_cache: Dict[Tuple[Optional[int], int], ExpiryOverviewPayload]
  bump_data_version() / get_data_version()   # atomic, lock-guarded
  invalidate_expiry_cache()                  # bumps version + drops stale entries
```

`get_expiry_overview()` joins all batches with `joinedload` twice (facility + medicine);
on a dashboard that loads summary, risk distribution, and activity in parallel this is
the heaviest read. The version-keyed cache removes that repeat cost while atomic version bumps on every mutation
keep correctness on every write path that can change batches, quantities, names, or the
demand map:

Proof: `tests/test_api_features.py::test_batch_create_update_delete_invalidates_expiry_cache`
(batch CRUD), `tests/test_security_bola.py::test_expiry_cache_invalidated_by_po_receive_and_prediction_run`
(PO receipt increments `total_batches` immediately; a prediction run empties the cache), and
`tests/test_forecast_uncertainty.py::test_expiry_cache_is_version_keyed` (cache keys carry the
current `data_version`; invalidation increments it atomically).

## 3. Frontend Bundle & Rendering

### Route-level code splitting
All 15 authenticated pages are `React.lazy` + `Suspense` (`frontend/src/App.tsx`), so the
initial shell ships only the layout, auth context, UI primitives and login page.

### Vendor chunking
`frontend/vite.config.ts` pins manual chunks:

| Chunk | Raw | Gzip (Vite build output, final run) |
|---|---|---|
| `charts` (Recharts) | 457.64 kB | 120.22 kB |
| `index` (app shell + shared, incl. ErrorBoundary + TanStack Query) | 253.58 kB | 81.10 kB |
| `react-vendor` | 180.16 kB | 59.37 kB |
| `icons` (lucide, tree-shaken) | 13.66 kB | 4.84 kB |
| `index` CSS | 29.77 kB | 6.07 kB |
| per-page chunks (14 lazy pages + icons) | 2.16 – 14.48 kB | 0.94 – 4.23 kB |
| **Total JS (20 chunks)** | | **301,988 bytes gzip** (measured with `gzip -c dist/assets/*.js | wc -c` on the final build) |

Recharts is isolated in its own chunk and is only downloaded by the three pages that
render charts (Dashboard, Reports, Facilities).

### Render discipline
- Dashboard issues its six reads with a single `Promise.all` — one round trip instead of six serial awaits.
- Predictions, Alerts, Reports and Users pages load through `useQueryResource` (TanStack Query): AbortController signals on every fetch, request deduplication by query key, and explicit cache invalidation on mutations.
- `useCallback` memoises the loader so filter changes do not re-create handlers.
- Tables render from already-derived arrays; no per-row API calls.
- Production build on the final verification run: **Vite phase 1.12 s; full `npm run build` (`tsc && vite build`) wall 2.26 s; 0 bytes of stderr**.
- `index.html` is served `Cache-Control: no-cache, no-store, must-revalidate` while hashed `/assets/*` chunks are `immutable` for 1 year (`main.py::add_cache_headers`), so a redeploy can never strand a cached shell on vanished chunks; the `ErrorBoundary` is the second line of defence.

## 4. Resource Footprint

| Resource | Value |
|---|---|
| Repository (incl. `.git`) | **< 5 MB** (4.27 MB measured pre-commit for this change set: 1,957,251 tracked-file bytes + `.git`; CI hygiene job enforces < 10 MB on a fresh clone) |
| Frontend JS shipped (gzip, all 20 chunks) | 301,988 bytes (measured `gzip -c dist/assets/*.js | wc -c` on the final build) |
| Backend runtime deps | FastAPI, SQLAlchemy, OR-Tools, scikit-learn, NumPy |
| Background threads | exactly one bounded warmup worker, joined on shutdown (`prediction_worker.shutdown(timeout=2.0)`) |
