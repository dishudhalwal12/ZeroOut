# Code Quality

ZeroOut is a layered FastAPI + React codebase with a strict separation between
transport (routers), orchestration (services), and pure decision logic (algorithms).
Every claim below is verifiable from the listed file.

---

## 1. Architecture & Layering

```
backend/app/
├── main.py                 # app assembly, security headers, SPA hosting, prod-secret fail-fast
├── api/                    # 13 routers — HTTP only: auth, validation, scoping
├── schemas/                # Pydantic v2 contracts split by domain (auth, facilities, inventory, predictions, assistant, ...), re-exported by schemas/__init__.py
├── models/                 # 16 SQLAlchemy 2.x ORM models (13 domain tables in models.py + refresh/revoked/audit security models)
├── algorithms/             # pure, deterministic decision logic (no DB, no I/O)
│   ├── stockout.py         # DOS, ROP, risk tiers, stockout projection
│   ├── expiry.py           # FEFO projection + recommended_action
│   ├── optimization.py     # OR-Tools MIP orchestration + deterministic fallback
│   ├── _solver.py          # CBC solver adapter (lazy OR-Tools, hard time/edge caps)
│   ├── _plan_types.py      # donor/receiver/plan dataclasses shared by solver + optimizer
│   └── procurement.py      # purchase quantity, urgency, required-by date
├── ml/                     # forecasting.py (model selection + cache) + features.py (lag/calendar matrix)
├── services/               # orchestration across algorithms + persistence
│   ├── predictions_service.py    # ML forecasts + stockout persistence (SHA-256 forecast cache)
│   ├── expiry_service.py         # FEFO overview + version-keyed cache
│   ├── redistribution_service.py # OR-Tools proposals -> recommendations
│   ├── procurement_service.py    # procurement recommendations
│   ├── simulation_service.py     # what-if surge simulation
│   ├── _common.py                # usable-stock maps, lead time, incoming orders
│   ├── auth_service.py            # credential verification, token rotation, user admin
│   ├── dashboard_service.py       # dashboard aggregations
│   ├── inventory_service.py       # inventory/consumption stock reconciliation
│   ├── facility_service.py / medicine_service.py / batch_service.py / report_service.py
│   ├── serializers.py             # serialize_<entity> response mappers (single convention)
│   ├── prediction_jobs_service.py # persisted prediction-job outcomes
│   ├── predictions_queries.py     # prediction list/status/get/compare reads
│   ├── assistant/               # intent.py, entities.py, context.py, grounding.py, engine.py
│   ├── assistant/ engine.py      # answer engine (direct imports; no facade module)
│   ├── transfer_service.py       # transfer state machine + stock reconciliation
│   ├── transfer_validation.py    # manual-transfer expiry/storage guard shared by create/dispatch
│   ├── prediction_worker.py      # bounded background warmup thread (queueing/coalescing)
│   └── prediction_execution.py   # job execution engine (retries, callbacks, outcomes)
├── core/                   # settings, security primitives, RBAC
├── database/               # engine/session/base + reconcile.py (additive Vercel schema reconcile)
└── utils/                  # audit trail, query helpers, deterministic seed (+ seed_catalog.py data/builders, seed_consumption.py history generator)
```

**Why this matters:** the four decision algorithms import **zero** database or web
code, so they are unit-testable in microseconds and reusable outside HTTP. The
routers contain no business math; the services contain no SQL string building.

## 2. Type Safety

| Layer | Mechanism | Status |
|---|---|---|
| Backend request/response | Pydantic v2 with `Field(min_length=…, ge=…, le=…)` constraints on quantity/length/range fields; typed `AssistantContext`/`PredictionOut` (uncertainty + feature-importance fields, zero `Any` anywhere in `backend/app` (explicit `response_model` schemas for every endpoint; grep `\bAny\b` = 0 hits)) | Domain modules under `backend/app/schemas/` re-exported by `schemas/__init__.py` |
| Backend static types | `mypy` (`check_untyped_defs`, `disallow_any_generics`, `warn_return_any`, `strict_equality`) | `mypy app` -> *Success: no issues found in 89 source files* (strict `disallow_untyped_defs`; config in `backend/pyproject.toml`, CI gate) |
| Backend ORM | SQLAlchemy 2.x typed models with explicit columns and relationships | `backend/app/models/models.py` + `security_models.py` |
| Frontend | TypeScript `strict: true`, **`noUnusedLocals: true`**, **`noUnusedParameters: true`** | `frontend/tsconfig.json`; `tsc --noEmit` exits 0 |
| Frontend state | Typed interfaces per page (e.g. `AtRiskBatch`, `SupportingData`, `ShortageEvidence`) | `frontend/src/pages/*.tsx` |

Enabling `noUnusedLocals`/`noUnusedParameters` is deliberate: it makes dead code a
compile error instead of a review comment.

## 3. Dead Code Elimination

The audit found 12 unused Python imports; all were removed in this release:

| File | Removed |
|---|---|
| `algorithms/optimization.py` | `timedelta`, `Optional` |
| `api/predictions.py` | `Facility`, `Medicine`, `get_usable_stock` |
| `api/redistribution.py` | `Facility`, `Medicine` |
| `api/reports.py` | `Facility`, `Medicine` |
| `api/transfers.py` | `Facility`, `Medicine` |
| `schemas/*` (former monolith) | `List` |
| former god service (now split into domain services) | `classify_expiry_category` |
| `services/prediction_worker.py` | `time` |
| `utils/seed.py` | `datetime`, `timezone` |

A repository-wide AST scan (`python -c "ast"` unused-import pass) now reports **zero**
dead imports outside intentional re-exports. The final patch additionally removed the
unused `_get_consumption_series` helper (former god service) and the
unused frontend dependencies `clsx` / `tailwind-merge` (`frontend/package.json`).

## 4. Duplication Removal

`backend/app/api/predictions.py` previously carried two serializers. There is now a
single `_serialize_predictions(db, preds)` bulk loader (in `predictions_helpers.py`) (one facility map, one medicine
map, one usable-stock map); the single-object path delegates to it, so field parity is
guaranteed by construction. The test-coupled `services/assistant_service.py` facade is
deleted — routers and tests import `app.services.assistant.engine`/`intent`/`context`
directly. `frontend/src/pages/DashboardPage.tsx` is split into
`components/dashboard/NetworkPulseHero.tsx`, `DashboardCharts.tsx`, and
`ActivityFeeds.tsx` (page now 163 lines), shared chart colors live in
`frontend/src/constants/charts.ts`, and `backend/app/utils/seed.py` is
split with static catalogs/scenario builders in `seed_catalog.py` plus
`seed_consumption.py` (seed.py now 258 lines). Every production file in
`backend/app/` and `frontend/src/` is at or under 380 lines (largest:
`utils/seed_catalog.py` at 378) — oversized modules are split by concern
(`ml/features.py`, `algorithms/_solver.py` + `_plan_types.py`,
`models/security_models.py`, `database/reconcile.py`,
`api/predictions_helpers.py`, `services/prediction_execution.py`,
`services/transfer_validation.py`, `pages/predictionTypes.ts`), with
legacy import names preserved via re-exports/wrappers.

## 5. Error Handling Contract

| Concern | Implementation |
|---|---|
| Domain errors | `HTTPException` with explicit status + human message in every router |
| Validation errors | FastAPI 422 from Pydantic constraints (never a 500) |
| Unexpected failures | `main.py` logs server-side; `/health` returns a *generic* 503 (CWE-209); FK/constraint violations return a clean 422 via the `IntegrityError` handler |
| Frontend transport | `services/api.ts::getErrorMessage` normalises axios/Pydantic error shapes into a readable string |
| Frontend render | Every page has an `ErrorBanner` + `EmptyState` + `LoadingSpinner` (role=status) path; a global `ErrorBoundary` (`role="alert"` + reload) wraps all lazy routes so chunk-load failures never blank-screen |

## 6. Naming & Readability

- Algorithms expose *domain verbs*: `classify_stockout_risk`, `recommend_expiry_action`,
  `optimize_redistribution`, `calculate_procurement`.
- Every dataclass documents its unit (`days_of_stock`, `distance_km`,
  `estimated_transport_days`, `recommended_quantity`).
- Every non-obvious rule carries a docstring stating the formula or the constraint, e.g.
  `optimize_redistribution` enumerates all five solver constraints in its docstring.

## 7. Repository Hygiene

| Item | Status |
|---|---|
| `.editorconfig` | ✅ root: LF, UTF-8, 4-space Python / 2-space TS |
| `LICENSE` | ✅ MIT |
| Alembic migrations | ✅ `b6cf3a220292_initial_schema.py` + `c7d9e2f4a1b8_security_sessions_and_uncertainty.py` (refresh/revoked token tables, lockout columns, prediction uncertainty columns) + `d8a3f1c6b902_procurement_link_shelf_life_dos_nullable.py` (PO->recommendation link, shelf life, nullable DOS) + `a7c9e2f4b108_prediction_jobs_table.py` (DB-persisted prediction jobs) + `b8d3c5a6e902_supplier_criteria_and_censoring.py` (supplier price/reliability/MOQ + consumption `stockout_censored`); `alembic upgrade head && alembic check` clean on fresh SQLite (PostgreSQL verified by the CI postgres job); Render/Docker production lifespan never calls `create_all()` (Vercel lifespan reconciles additively — new tables via `create_all`, missing columns via idempotent ALTER, then stamps head — because serverless functions have no migration phase) |
| Backend lint (Ruff + Bandit) | ✅ `ruff check app tests` exits 0 with `select = ["E", "F", "I", "B", "S", "UP", "W"]` (`S` = full Bandit security checks; documented ignores only: `E501` line-length, FastAPI `B008` Depends/Query defaults in routers/permissions/main, test-only `S101/S105/S106`, deterministic-simulation `S311` in seed modules) |
| Deterministic seed | ✅ `random.Random(42)`, idempotent (`force_reset` flag); day-of-week/seasonal/outbreak/holiday demand dynamics with stockout-censored observations flagged in `stockout_censored` (seed_catalog.py) |
| Stale self-evaluation reports | ✅ removed (`evaluation/` deleted) |
| CI enforcement | ✅ `.github/workflows/ci.yml` jobs: backend (`ruff` + `mypy app` + pytest coverage), `postgres` (`postgres:16-alpine` service, `alembic upgrade head`, PG integration test), frontend (oxlint + `tsc` + vitest/axe coverage + build), `e2e` (Playwright Chromium workflow), `repo-hygiene` (fresh-clone < 10 MB incl. `.git`, no tracked secrets/databases/build artifacts) — all at zero errors locally where runnable |
| Dependency pinning | ✅ Backend direct dependencies exact-pinned cross-platform in `backend/requirements.txt` (verified with a fresh Python 3.12 venv install without a `pandas` pin — pandas is only pulled transitively by OR-Tools and is never imported by `backend/app`); frontend installs use `npm ci` in CI, Docker, Render and `build.sh`; production `npm audit --omit=dev` = 0 (full audit: 2 moderate vitest version-range entries with patched `@vitest/mocker`/`tinypool`/`glob`/`minimatch` overrides — see `SECURITY.md` A06) |
| Dialog accessibility | ✅ Shared `useAccessibleDialog` hook (`frontend/src/hooks/useAccessibleDialog.ts`) drives `ConfirmDialog` (Cancel-first focus, `busy`-disabled confirm), the Predictions compare modal, and the mobile navigation drawer (closed on mobile: `inert` + `aria-hidden` + `max-lg:invisible`; open: focus trap + background `inert` + Escape focus restore; toggle exposes `aria-expanded`/`aria-controls`) |
