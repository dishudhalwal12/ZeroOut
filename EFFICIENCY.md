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
python -c "…forecast_daily_demand(series)…"   →   3.91 ms / pair
extrapolated for the seeded 892 inventory pairs →   ≈ 3.49 s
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
| Expiry projection cache | 10-second in-memory TTL keyed by `facility_id`, invalidated **explicitly** on every batch, inventory, transfer, and reseed mutation |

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
keeps correctness:

Proof: `tests/test_api_features.py::test_batch_create_update_delete_invalidates_expiry_cache`
asserts the batch count increments immediately after a create — i.e. the cache is
invalidated, not stale.

## 3. Frontend Bundle & Rendering

### Route-level code splitting
All 15 authenticated pages are `React.lazy` + `Suspense` (`frontend/src/App.tsx`), so the
initial shell ships only the layout, auth context, UI primitives and login page.

### Vendor chunking
`frontend/vite.config.ts` pins manual chunks:

| Chunk | Raw | Gzip |
|---|---|---|
| `charts` (Recharts) | 437.19 kB | 115.93 kB |
| `index` (app shell + shared) | 174.54 kB | 55.59 kB |
| `react-vendor` | 163.90 kB | 53.43 kB |
| `icons` (lucide, tree-shaken) | 18.99 kB | 4.27 kB |
| per-page chunks | 1.6 – 9.7 kB | 0.7 – 3.1 kB |

Recharts is isolated in its own chunk and is only downloaded by the three pages that
render charts (Dashboard, Reports, Facilities).

### Render discipline
- Dashboard issues its six reads with a single `Promise.all` — one round trip instead of six serial awaits.
- `useCallback` memoises the loader so filter changes do not re-create handlers.
- Tables render from already-derived arrays; no per-row API calls.
- Production build measured at **~0.9 s** (`npx vite build`, 928–934 ms across runs).

## 4. Resource Footprint

| Resource | Value |
|---|---|
| Repository (incl. `.git`) | **< 2 MB** (see README badge) |
| Frontend JS shipped (gzip, all chunks) | ≈ 233 kB |
| Backend runtime deps | FastAPI, SQLAlchemy, OR-Tools, scikit-learn, NumPy, Pandas |
| Background threads | exactly one bounded warmup worker, joined on shutdown (`prediction_worker.shutdown(timeout=2.0)`) |
