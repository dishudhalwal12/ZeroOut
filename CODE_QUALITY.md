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
├── schemas/                # Pydantic v2 request/response contracts
├── models/                 # 13 SQLAlchemy 2.x ORM models
├── algorithms/             # pure, deterministic decision logic (no DB, no I/O)
│   ├── stockout.py         # DOS, ROP, risk tiers, stockout projection
│   ├── expiry.py           # FEFO projection + recommended_action
│   ├── optimization.py     # OR-Tools MIP + deterministic fallback
│   └── procurement.py      # purchase quantity, urgency, required-by date
├── ml/forecasting.py       # model selection + chronological validation
├── services/               # orchestration across algorithms + persistence
│   ├── intelligence_service.py   # predictions, expiry, redistribution, procurement, simulation
│   ├── assistant_service.py      # grounded decision assistant
│   ├── transfer_service.py       # transfer state machine + stock reconciliation
│   └── prediction_worker.py      # bounded background warmup thread
├── core/                   # settings, security primitives, RBAC
├── database/               # engine/session/base
└── utils/                  # audit trail, query helpers, deterministic seed
```

**Why this matters:** the four decision algorithms import **zero** database or web
code, so they are unit-testable in microseconds and reusable outside HTTP. The
routers contain no business math; the services contain no SQL string building.

## 2. Type Safety

| Layer | Mechanism | Status |
|---|---|---|
| Backend request/response | Pydantic v2 with `Field(min_length=…, ge=…, le=…)` constraints on quantity/length/range fields | All 42 schema classes in `backend/app/schemas/schemas.py` validated |
| Backend ORM | SQLAlchemy 2.x typed models with explicit columns and relationships | `backend/app/models/models.py` |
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
| `schemas/schemas.py` | `List` |
| `services/assistant_service.py` | `Inventory` |
| `services/intelligence_service.py` | `classify_expiry_category` |
| `services/prediction_worker.py` | `time` |
| `utils/seed.py` | `datetime`, `timezone` |

A repository-wide AST scan (`python -c "ast"` unused-import pass) now reports **zero**
dead imports outside intentional re-exports. The final patch additionally removed the
unused `_get_consumption_series` helper (`services/intelligence_service.py`) and the
unused frontend dependencies `clsx` / `tailwind-merge` (`frontend/package.json`).

## 4. Duplication Removal

`backend/app/api/predictions.py` previously carried two serializers. There is now a
single `_serialize_predictions(db, preds)` bulk loader (one facility map, one medicine
map, one usable-stock map); the single-object path delegates to it, so field parity is
guaranteed by construction.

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
| Alembic migrations | ✅ `backend/alembic/versions/b6cf3a220292_initial_schema.py` |
| Deterministic seed | ✅ `random.seed(42)`, idempotent (`force_reset` flag) |
| Stale self-evaluation reports | ✅ removed (`evaluation/` deleted) |
| CI enforcement | ✅ `.github/workflows/ci.yml` (Node 22, matching `Dockerfile`) runs `ruff check app tests`, `npm run lint` (oxlint), `tsc --noEmit`, both suites with coverage, and a production build — all at zero errors |
| Dependency pinning | ✅ Backend direct dependencies exact-pinned cross-platform in `backend/requirements.txt` (verified with a fresh Python 3.12 venv install without a `pandas` pin — pandas is only pulled transitively by OR-Tools and is never imported by `backend/app`); frontend installs use `npm ci` in CI, Docker, Render and `build.sh`; production `npm audit --omit=dev` = 0 (full audit: 2 moderate vitest version-range entries with patched `@vitest/mocker`/`tinypool`/`glob`/`minimatch` overrides — see `SECURITY.md` A06) |
| Dialog accessibility | ✅ Shared `useAccessibleDialog` hook (`frontend/src/hooks/useAccessibleDialog.ts`) drives `ConfirmDialog` (Cancel-first focus, `busy`-disabled confirm), the Predictions compare modal, and the mobile navigation drawer (closed on mobile: `inert` + `aria-hidden` + `max-lg:invisible`; open: focus trap + background `inert` + Escape focus restore; toggle exposes `aria-expanded`/`aria-controls`) |
