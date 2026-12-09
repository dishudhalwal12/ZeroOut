# ZeroOut — Render Startup Bottleneck Investigation Report

**Date:** 2026-12-05  
**Repository:** `https://github.com/abhhe/zeroout` (`main` @ `82dbae7`)  
**Deployment:** `https://zeroout-sopg.onrender.com`  
**Mode:** Read-Only Investigation (no source code, schema, or Render settings modified)

---

## 1. Confirmed Root Causes & Live Verification

### Live Render Probe Results (`https://zeroout-sopg.onrender.com`)
- **Initial Cold Probe (25s timeout):** Timed out (`ReadTimeout`) on `/`, `/health`, `/docs`, and `/favicon.ico`.
- **Follow-up Probe (after container woke up, 60s/25s timeout):**
  - `/health`: **`200 OK`** in `1.30s` — `{"status":"healthy","database":"connected","app":"ZeroOut"}`
  - `/docs`: **`200 OK`** in `0.71s` — Swagger UI HTML
  - `/`: **`200 OK`** in `2.17s` — React `index.html`
  - `/favicon.ico`: **`200 OK`** in `1.69s` — `favicon.svg`

### Why the Initial 25s Probe Timed Out
1. **Confirmed — Render Free-Tier Cold Start / Instance Suspension:** Render free-tier instances spin down after inactivity. Waking the container and importing Python scientific packages (`import app.main` takes `4.43s` locally on a multi-core desktop CPU, and substantially longer on Render's shared 0.1 vCPU) exceeds 25s on a cold wake-up.
2. **Confirmed (First-Boot Only) — Synchronous `run_predictions(db)` in `lifespan`:** When the `predictions` table is empty (`db.query(Prediction).count() == 0`), `lifespan` synchronously trains `RandomForestRegressor` and `GradientBoostingRegressor` for all **356** seeded `(facility_id, medicine_id)` inventory pairs before `yield` (meaning FastAPI does not accept HTTP requests until all 356 fits complete). Once `predictions` is populated in PostgreSQL, subsequent restarts skip `run_predictions(db)`.
3. **Ruled Out:**
   - **External API calls during startup:** None (`GEMINI_API_KEY` is only used inside `assistant_service.py` on `/api/assistant/chat`).
   - **Database seeding / connection:** Local `seed_database` takes `1.22s`; live `/health` DB query (`SELECT 1`) takes `1.30s` over HTTPS.

---

## 2. Exact File & Function References
- `backend/app/main.py` — `lifespan(_app: FastAPI)` (lines 42–58)
- `backend/app/services/intelligence_service.py` — `run_predictions(db, facility_id=None, medicine_id=None)` (lines 78–158)
- `backend/app/ml/forecasting.py` — `forecast_daily_demand(daily_quantities)` (lines 33–145)

---

## 3. Relevant Code Excerpts

`backend/app/main.py` (lines 42–58):
```python
@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        if settings.ENVIRONMENT == "production" and settings.SECRET_KEY.startswith("dev-insecure"):
            logger.critical("SECURITY WARNING: Default development SECRET_KEY is active in production!")
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_database(db, force_reset=False)
            if db.query(Prediction).count() == 0:
                run_predictions(db)
        finally:
            db.close()
    except Exception:
        logger.exception("Error during application startup initialization")
    yield
```

`backend/app/services/intelligence_service.py` (lines 95–102):
```python
    inventories = query.all()
    generated: List[Prediction] = []

    for inv in inventories:
        series = _get_consumption_series(db, inv.facility_id, inv.medicine_id)
        forecast = forecast_daily_demand(series)
```

---

## 4. Startup Execution Sequence
1. Uvicorn imports `app.main` (imports FastAPI, SQLAlchemy, Pandas, NumPy, Scikit-learn, OR-Tools).
2. `lifespan` enters before accepting requests:
   - Checks `SECRET_KEY` in production.
   - Runs `Base.metadata.create_all(bind=engine)`.
   - Opens `SessionLocal()`, runs `seed_database(db, force_reset=False)` (no-op if facilities already exist).
   - Checks `db.query(Prediction).count() == 0`; if empty, runs `run_predictions(db)` synchronously across all active `Inventory` rows (356 rows on fresh seed), fitting 7-day Moving Average + Random Forest + Gradient Boosting sequentially per row with `>= 21` days of history.
   - Closes `db` and reaches `yield` → Uvicorn begins serving `/health`, `/`, `/docs`, and `/api/*`.

---

## 5. Actual Local Measurements (Fresh Temporary SQLite DB)
- `import app.main`: **`4.43s`**
- `seed_database(db)`: **`1.22s`**
- `run_predictions(db)` (**356** pairs): **`16.90s`**
- **Total cold-start before first HTTP request (empty DB):** **`22.55s`** locally (and significantly longer on Render free-tier 0.1 vCPU).
- **Render runtime logs:** Not directly accessible from this workspace (Render dashboard logs are external); live HTTP probes confirmed `200 OK` on `/health` (`1.30s`), `/docs` (`0.71s`), `/` (`2.17s`), and `/favicon.ico` (`1.69s`) once awake.

---

## 6. Database & ML Impact
- On a fresh database, `run_predictions` executes 356 × (1 consumption query + 1 PO query + 1 batch query + 1 existing prediction lookup + 1 alert lookup) plus sequential `RandomForestRegressor` and `GradientBoostingRegressor` fits.
- On subsequent restarts (when `Prediction` rows already exist), `lifespan` skips `run_predictions(db)` completely.

---

## 7. Recommended Correction (Smallest Safe Fix)
**Hybrid Approach (Option A + Controlled Fast Baseline / Background Warmup):**
1. Remove synchronous `run_predictions(db)` from blocking `lifespan` before `yield`.
2. Instead, during `lifespan` (or on first empty-prediction startup), spawn a single **bounded** `asyncio.create_task` / daemon thread that creates its **own** `SessionLocal()` inside the worker, checks `if db.query(Prediction).count() == 0`, runs `run_predictions(db)` safely, and closes `db` in a `finally` block (with an `asyncio.Lock` / module flag so duplicate runs never overlap, and clean cancellation on shutdown).
3. Meanwhile, FastAPI reaches `yield` in **`< 2s`** after seeding, so `/health` immediately passes Render's health check and `/` serves the React UI without timing out.

---

## 8. Alternative Solutions Considered
- **Option A (Remove startup prediction entirely):** Fast startup, but first user opening Dashboard triggers synchronous `run_predictions(db)` in `/api/dashboard/summary` (unless `/api/dashboard/summary` also triggers background warmup or returns 0 risks until ready).
- **Option C (Lightweight Moving Average on startup, ML on demand):** Fast startup (`< 1s` for 356 moving averages), but dashboard initially shows Moving Average instead of RF/GB until user clicks "Run Stockout Analysis".
- **Option D (Persist `.joblib` models):** Adds binary model storage complexity and violates the hackathon repo `< 10 MB` constraint if committed.

---

## 9. Risks & Regression Possibilities
- **Session lifecycle risk:** A background task MUST open and close its own `SessionLocal()`, never reusing the `lifespan` `db` session.
- **Race condition risk:** If `/api/dashboard/summary` is hit while background warmup is still running, `Prediction` count could be partial; guard with an idempotent lock or `db.query(Prediction).count()` check + upsert.

---

## 10. Exact Verification Plan (When Authorized)
1. Implement bounded background warmup with its own `SessionLocal()` and idempotent lock in `backend/app/main.py`.
2. Measure local startup time to `yield` (`< 3s` target) and verify `Prediction` count reaches 356 without duplicate rows or closed-session errors.
3. Run `cd backend; .\.venv\Scripts\python.exe -m pytest -v` (13+ tests) and `cd frontend; npm test` (7 tests).
4. Push to `main` and re-probe `https://zeroout-sopg.onrender.com/health`, `/`, and `/docs`.
