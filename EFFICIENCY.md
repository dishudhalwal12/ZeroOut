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
`optimization.py` builds the CBC model on the **eligible edge list** `E` (donor batch ×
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
If CBC is unavailable, returns `None`, or returns anything other than
`OPTIMAL`/`FEASIBLE` (e.g. `INFEASIBLE`), the engine falls back to a deterministic
**FEFO-then-distance** greedy plan. The API therefore never returns an empty proposal
list merely because the solver failed.

Proof: `tests/test_algorithm_edge_cases.py::test_redistribution_fallback_when_ortools_reports_infeasible`
and `::test_redistribution_fallback_when_ortools_unavailable`.

### ML forecasting cost
`ml/forecasting.py` selects among three candidates (7-day moving average, Random
Forest, Gradient Boosting) using a chronological 80/20 holdout. Measured cost per
facility-medicine pair with 60 days of history:

```
python -c "…forecast_daily_demand(series)…"   →   3.95 ms / pair (measured, final run)
extrapolated for the seeded 356 inventory pairs →   ≈ 1.41 s
```

Forecasting runs in a bounded background worker at startup
(`services/prediction_worker.py`) so the first HTTP request is never blocked by model
training.

## 2. Database Access

| Pattern | Implementation |
|---|---|
| N+1 elimination | Bulk maps in `intelligence_service.py` (`get_usable_stock_map`, one grouped aggregate query) and `utils/queries.py` (facility/medicine maps) |
| Eager loading | `joinedload` on every relationship serialized in a list response |
| Aggregate SQL | `func.sum` / `func.count` / `case()` instead of Python-side aggregation for dashboard KPIs |
| Expiry projection cache | 10-second in-memory TTL keyed by `facility_id`, invalidated **explicitly** on batch/inventory CRUD, every transfer step, PO receipt, `run_predictions` (demand inputs changed), facility/medicine update-or-delete, and demo reseed |
| Bounded list endpoints | `GET /api/batches`, `/api/inventory`, `/api/transfers`, `/api/procurement/recommendations`, `/api/redistribution/recommendations`, `/api/suppliers`, `/api/purchase-orders`, `/api/users`, `/api/medicines` and `/api/facilities` accept `limit` (default 200, max 1000) + `offset` (default 0); `GET /api/predictions` accepts `limit` (default 500, max 2000) + `offset` (default 0); the UI requests `?limit=1000` where completeness matters |
| Dashboard aggregates | Summary KPIs use grouped `GROUP BY` queries (risk level, recommendation type/status, transfer status) instead of sequential single-status `COUNT(*)` queries (`dashboard.py`) |

### Expiry overview caching

```
backend/app/services/intelligence_service.py
  EXPIRY_CACHE_TTL_SECONDS = 10.0
  _expiry_overview_cache: Dict[Optional[int], Tuple[float, Dict]]
  invalidate_expiry_cache()
```

`get_expiry_overview()` joins all batches with `joinedload` twice (facility + medicine);
on a dashboard that loads summary, risk distribution, and activity in parallel this is
the heaviest read. The TTL cache removes that repeat cost while explicit invalidation
keeps correctness on every write path that can change batches, quantities, names, or the
demand map:

Proof: `tests/test_api_features.py::test_batch_create_update_delete_invalidates_expiry_cache`
(batch CRUD) and `tests/test_patch_regressions.py::test_expiry_cache_invalidated_by_po_receive_and_prediction_run`
(PO receipt increments `total_batches` immediately; a prediction run empties the cache).

## 3. Frontend Bundle & Rendering

### Route-level code splitting
All 15 authenticated pages are `React.lazy` + `Suspense` (`frontend/src/App.tsx`), so the
initial shell ships only the layout, auth context, UI primitives and login page.

### Vendor chunking
`frontend/vite.config.ts` pins manual chunks:

| Chunk | Raw | Gzip (Vite build output, final run) |
|---|---|---|
| `charts` (Recharts) | 446.80 kB | 118.43 kB |
| `index` (app shell + shared, incl. ErrorBoundary) | 208.24 kB | 68.51 kB |
| `react-vendor` | 180.16 kB | 59.37 kB |
| `icons` (lucide, tree-shaken) | 11.08 kB | 4.05 kB |
| `index` CSS | 22.96 kB | 4.94 kB |
| per-page chunks (15) | 2.12 – 9.68 kB | 0.92 – 3.11 kB |
| **Total JS (19 chunks, gzip)** | | **280.42 kB** (sum of Vite’s per-chunk gzip figures) |

Recharts is isolated in its own chunk and is only downloaded by the three pages that
render charts (Dashboard, Reports, Facilities).

### Render discipline
- Dashboard issues its six reads with a single `Promise.all` — one round trip instead of six serial awaits.
- `useCallback` memoises the loader so filter changes do not re-create handlers.
- Tables render from already-derived arrays; no per-row API calls.
- Production build on the final verification run: **Vite phase 1.06 s; full `npm run build` (`tsc && vite build`) wall 1.98 s**.
- `index.html` is served `Cache-Control: no-cache, no-store, must-revalidate` while hashed `/assets/*` chunks are `immutable` for 1 year (`main.py::add_cache_headers`), so a redeploy can never strand a cached shell on vanished chunks; the `ErrorBoundary` is the second line of defence.

## 4. Resource Footprint

| Resource | Value |
|---|---|
| Repository (incl. `.git`) | **< 2.2 MB** |
| Frontend JS shipped (gzip, all 19 chunks) | 280.42 kB (sum of Vite’s per-chunk gzip figures = 280,420 bytes at Vite’s rounded precision) |
| Backend runtime deps | FastAPI, SQLAlchemy, OR-Tools, scikit-learn, NumPy |
| Background threads | exactly one bounded warmup worker, joined on shutdown (`prediction_worker.shutdown(timeout=2.0)`) |
