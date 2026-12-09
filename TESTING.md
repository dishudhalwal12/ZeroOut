# Testing & Quality Gates

Every number in this document was produced by running the commands shown, in this
repository, at the commit being evaluated.

---

## 1. Summary Scorecard

| Suite | Command | Result | Coverage |
|---|---|---|---|
| Backend (pytest) | `cd backend && pytest -v --cov=app --cov-branch` | **178 passed, 0 failed** (80.02 s final run, zero warnings) | **98.32 %** statements (2,918 stmts, 49 missed) / **91.78 %** branches (706 branches, 58 partial); combined 97.05 % |
| Frontend (vitest) | `cd frontend && npm run test:coverage` | **77 passed, 0 failed** (7 files, zero stderr) | **99.02 %** statements / **89.77 %** branches / **80.51 %** funcs |
| Backend lint | `cd backend && ruff check app tests` | **All checks passed** (0 errors) | — |
| Frontend lint | `cd frontend && npm run lint` (oxlint) | **0 errors, 0 warnings** (exit 0) | — |
| Type check | `cd frontend && npx tsc --noEmit` | **0 errors** (strict + `noUnusedLocals` + `noUnusedParameters`) | — |
| Production build | `cd frontend && npm run build` | **✓ Vite phase 1.06 s; full `tsc && vite build` wall 1.98 s** (final measured run) | — |
| Dependencies audit | `npm audit --omit=dev` / `npm audit` | **Production: 0 vulnerabilities (exit 0). Full: 2 moderate (exit 1)** — the `vitest`/`@vitest/coverage-v8` version-range entries for GHSA-82fw-gwwq-j7x9; resolved `@vitest/mocker` (4.1.12), `tinypool` (2.2.0), `glob` (14.0.9) and `minimatch` (11.0.12) are patched via `package.json` overrides on the clean non-breaking vitest 3.2.7 line (vitest 4/5 changed v8 statement accounting to 82.25 % and introduced jsdom uncaught-error reporting, so 3.2.7 + overrides is retained) | — |
| **Total automated tests** | | **255** | |

## 2. Backend Suite (178 tests)

| File | Tests | What it proves |
|---|---|---|
| `tests/test_algorithm_edge_cases.py` | 43 (49 collected with parametrisation) | DOS/ROP edge cases (zero stock, zero demand, negative input), every risk tier, critical-medicine bonus, stockout projection with/without incoming POs, FEFO ordering, all five expiry actions, OR-Tools fallback on `INFEASIBLE` **and** on unavailability, greedy determinism, storage/expiry/same-facility exclusions, procurement math |
| `tests/test_api_features.py` | 17 | Dashboard KPIs, prediction run + risk filter, redistribution proposals, procurement approve, simulation deltas, batch CRUD **with cache-invalidation proof**, consumption history, CSV export, alert resolution, audit log, admin-only user management, facility scoping, unauthenticated rejection |
| `tests/test_security_controls.py` | 17 | Security headers on success **and** error responses, CSP scoping, HSTS production-only, path-traversal unit + HTTP (`%2e%2e%2f`), cross-facility transfer **403**, CWE-209 health sanitisation, rate-limiter registry (15/20/3/10/5/10 per minute), real **429** on the 16th login, expiry `recommended_action` exposure, grounded assistant evidence, deterministic fallback, admin reset RBAC, no secrets/databases in the repo |
| `tests/test_assistant_and_crud.py` | 10 | All six deterministic assistant intents (expiry, redistribution, procurement, surge, default-with-WHY, empty-state), medicine CRUD, invalid-payload 422, facility CRUD, inventory reserved-quantity update |
| `tests/test_api_and_security.py` | 7 | Pre-existing end-to-end workflows: RBAC, redistribution→procurement chain, transfer guards, model comparison, PO lifecycle, SPA routes, CSV/reset |
| `tests/test_algorithms.py` | 6 | Core algorithm contracts (normal/zero cases, incoming stock, FEFO categories, MIP constraints, procurement, ML baseline vs model comparison) |
| `tests/test_prediction_worker.py` | 4 | Worker lifecycle, idempotency, duplicate-job prevention, retry/terminal failure, non-blocking lifespan startup |
| `tests/test_patch_regressions.py` | 19 | Final-patch regressions: BOLA 403s (alert resolve, PO receive, prediction by-ID/compare, redistribution analyze, audit logs, transfer dispatch/receive), facility-less-manager fail-closed, mocked Gemini HTTP success + failure fallback, day-0 incoming PO credit, expiry-safe transfer batch merge, worker `/status` sanitization, production-secret fail-fast, expiry-cache invalidation on PO receive + prediction run, bounded predictions GET |
| `tests/test_surgical_patch.py` | 18 | Transfer creation/dispatch rejecting transit+buffer/storage violations, `transportation_time_days` bound (422), procurement approve/reject 409 state guards, consumption `>0` (422) + missing-inventory 404, facility-scoped `/api/predictions/status` count, production docs gating, expiry `demand_source` (`prediction` vs explicit `default_fallback`), assistant expiry/surge grounded accuracy, Gemini ungrounded/empty fallback, deterministic Transfer → Inventory → MedicineBatch row-lock ordering on approve/reject/dispatch/receive + PO receipt with sequential double-operation stock invariants, bounded `limit`/`offset` pagination on suppliers/purchase-orders/users/medicines/facilities/predictions |
| `tests/test_patch_coverage.py` | 13 | Branch coverage lift: procurement reject/suppliers/PO-list scoping + reference guards, PO-receive inventory creation, transfer proposal guards + reject-releases-reservation, destination-inventory creation on receive, inventory create/update guards, user register/update guards, facility-scoped dashboard branches, batch guards/filters, prediction status + 404 edges, assistant action branches |
| `tests/test_coverage_lift.py` | 18 | Final-fix regressions: facility-scoped `last_count == persisted_predictions` on `/api/predictions/status`, the real `get_db()` generator lifecycle/close, `postgres://`/`postgresql://` URL normalization and host/CORS list parsing, malformed-hash Argon2 failure + garbage-JWT decoding, four malformed/unknown token subjects (401), inactive-user login 403, invalid-role register/update 400, facility duplicate/404 branches, medicine invalid-criticality/duplicate/404 branches, facility-scoped reports summary + CSV export, inventory reserved>total 400 + FEFO batch deduction on decrease, transfers `status` filter, simulation missing-inventory 404, bounded procurement/redistribution recommendation pagination, short/empty forecast-series helpers |

### Coverage by module (backend, combined 97.05 % — 2,918 statements / 49 missed = 98.32 %; 706 branches / 58 partial = 91.78 %)

Final `pytest -v --cov=app --cov-branch --cov-report=term-missing` run (no `frontend/dist` present, as in a fresh clone), per-module combined `Cover`:

| Module | Cover | Module | Cover |
|---|---|---|---|
| `algorithms/expiry.py` | 100 % | `api/transfers.py` | 100 % |
| `algorithms/procurement.py` | 100 % | `core/config.py` | 100 % |
| `algorithms/stockout.py` | 100 % | `core/permissions.py` | 100 % |
| `algorithms/optimization.py` | 95 % | `core/security.py` | 100 % |
| `api/assistant.py` | 100 % | `database/session.py` | 96 % |
| `api/auth.py` | 99 % | `main.py` | 89 % |
| `api/batches.py` | 98 % | `ml/forecasting.py` | 94 % |
| `api/dashboard.py` | 100 % | `models/models.py` | 100 % |
| `api/facilities.py` | 100 % | `schemas/schemas.py` | 100 % |
| `api/inventory.py` | 97 % | `services/assistant_service.py` | 97 % |
| `api/medicines.py` | 100 % | `services/intelligence_service.py` | 96 % |
| `api/predictions.py` | 98 % | `services/prediction_worker.py` | 97 % |
| `api/procurement.py` | 99 % | `services/transfer_service.py` | 88 % |
| `api/redistribution.py` | 91 % | `utils/queries.py` | 100 % |
| `api/reports.py` | 100 % | `utils/seed.py` | 99 % |
| `api/simulation.py` | 100 % |  |  |

Statement/branch detail per module is printed by `pytest --cov-branch --cov-report=term-missing` (e.g. `services/intelligence_service.py` 313 stmts / 8 missed, 110 branches / 10 partial).

## 3. Frontend Suite (77 tests)

| File | Tests | What it proves |
|---|---|---|
| `src/test/App.test.tsx` | 9 | Login quick-fill + error banner, UI primitives, layout navigation, AI assistant response, simulation what-if, transfers/procurement rendering, dashboard KPIs + warm-up banner, redistribution fallback |
| `src/test/a11y.test.tsx` | 11 | `AccessibleChart` `role="img"` + sr-only table twin, `LoadingSpinner` `role="status"`, `ConfirmDialog` ARIA + Escape + focus trap + focus restoration, skip link + `main` landmark + keyboard backdrop, mobile navigation drawer (`aria-expanded`/`aria-controls`, closed-drawer `inert` + `aria-hidden` + `max-lg:invisible`, open-drawer focus trap + background `inert` + Escape focus restore), four dashboard charts with `role="img"`, Expiry **Recommended Action** column with `scope="col"`, Assistant Decision Evidence panel |
| `src/test/pages.test.tsx` | 8 | Smoke render of Facilities, Inventory, Alerts, Reports (with two accessible charts), Medicines, Predictions, Settings, Users |
| `src/test/app-routes.test.tsx` | 4 | Real `<App/>` tree: unauthenticated redirect to Login, lazy-loaded Dashboard at `/`, lazy Predictions route, unknown-path redirect — `App.tsx` coverage 100 % |
| `src/test/redistribution-expiry-dialogs.test.tsx` | 13 | Redistribution analyze with edited weights, create-transfer-from-proposal payload, unmatched-critical → procurement navigation, analyze/create/load error branches; Expiry FEFO badges/rationale incl. `default_fallback` note, search/category filters, add-batch form success/cancel/failure, dispose confirm flow; `ConfirmDialog` Cancel-first focus + busy-disabled confirm; Predictions compare modal Escape/Tab-trap/focus-restore |
| `src/test/interactions.test.tsx` | 17 | Facilities/Medicines create+search+delete flows, Inventory edit/save/cancel, Predictions run+compare dialog+risk filter, Procurement approve/reject/Create-PO/receive/analyze, Transfers approve/dispatch/receive/reject via confirm dialogs, Users create, Alerts resolve, Settings demo-reset, `ErrorBoundary` fallback, `services/api.ts` interceptors + `getErrorMessage` shapes, AuthContext bootstrap/logout |
| `src/test/coverage-lift.test.tsx` | 15 | Final-fix regressions: `ConfirmDialog` busy guard (Escape, backdrop click and empty Tab-trap all ignored while busy; dismissal works after `busy` clears), LoginPage skip link + `<main id="main-content">` landmark + successful sign-in token storage, Reports CSV export success (blob anchor) / export-failure banner / summary-failure empty charts, Simulation all-override run with both redistribution branches, null-stockout rendering and Reset Scenario, simulation-failure banner, Dashboard rich alerts/audit rows incl. unknown risk-level colour fallback, facility/window filter changes, quick-action and View-All navigation clicks, dashboard load-failure banner + dismiss, DashboardLayout open/close/backdrop/nav-link/sign-out handlers, `Dismiss error` callbacks on Alerts/Expiry/Facilities/Inventory/Medicines/Predictions/Procurement/Redistribution/Transfers/Users load failures, login and settings-reset failure dismissals, Assistant form typing/submit and failure dismiss |

Frontend coverage by file (v8, final run — statements / branches / funcs verbatim):

| File | Stmts | Branch | Funcs |
|---|---|---|---|
| All files | 99.02 % | 89.77 % | 80.51 % |
| `src/App.tsx` | 100 % | 88.88 % | 100 % |
| `src/components/ErrorBoundary.tsx` | 100 % | 100 % | 80 % |
| `src/components/UI.tsx` | 100 % | 97.61 % | 100 % |
| `src/contexts/AuthContext.tsx` | 100 % | 94.44 % | 100 % |
| `src/hooks/useAccessibleDialog.ts` | 100 % | 92.3 % | 100 % |
| `src/layouts/DashboardLayout.tsx` | 99.41 % | 91.42 % | 71.42 % |
| `src/pages/AlertsPage.tsx` | 97.02 % | 88.23 % | 80 % |
| `src/pages/AssistantPage.tsx` | 100 % | 88.88 % | 100 % |
| `src/pages/DashboardPage.tsx` | 100 % | 100 % | 100 % |
| `src/pages/ExpiryPage.tsx` | 100 % | 86.76 % | 88.23 % |
| `src/pages/FacilitiesPage.tsx` | 99.23 % | 88.57 % | 57.89 % |
| `src/pages/InventoryPage.tsx` | 97.27 % | 80.76 % | 77.77 % |
| `src/pages/LoginPage.tsx` | 98.38 % | 84.61 % | 100 % |
| `src/pages/MedicinesPage.tsx` | 97.3 % | 78.78 % | 57.89 % |
| `src/pages/PredictionsPage.tsx` | 97.61 % | 77.77 % | 77.77 % |
| `src/pages/ProcurementPage.tsx` | 97.21 % | 83.33 % | 84.61 % |
| `src/pages/RedistributionPage.tsx` | 100 % | 96.66 % | 90 % |
| `src/pages/ReportsPage.tsx` | 100 % | 100 % | 66.66 % |
| `src/pages/SettingsPage.tsx` | 100 % | 100 % | 66.66 % |
| `src/pages/SimulationPage.tsx` | 100 % | 100 % | 90.9 % |
| `src/pages/TransfersPage.tsx` | 98.87 % | 89.65 % | 80 % |
| `src/pages/UsersPage.tsx` | 98.57 % | 81.81 % | 70 % |
| `src/services/api.ts` | 96.96 % | 90.9 % | 100 % |

Test execution is warning-free: shared `renderPage` helpers flush effects inside `act(...)`, `ResponsiveContainer` is mocked to a fixed 600×400 box in `src/test/setup.ts`, React Router v7 enables its future behaviours by default (zero future-flag warnings), and the 401-interceptor test stubs `window.location`.

## 4. Coverage Configuration (reproducible)

**Backend** — `backend/pytest.ini`
```ini
[pytest]
pythonpath = .
testpaths = tests
addopts = --cov=app --cov-branch --cov-report=term-missing --cov-report=xml:coverage.xml
filterwarnings =
    ignore:builtin type SwigPyPacked has no __module__ attribute:DeprecationWarning
    ignore:builtin type SwigPyObject has no __module__ attribute:DeprecationWarning
    ignore:builtin type swigvarlink has no __module__ attribute:DeprecationWarning
    ignore:Using `httpx` with `starlette.testclient` is deprecated:DeprecationWarning
    ignore:Using `httpx` with `starlette.testclient` is deprecated:UserWarning
```
`pytest-cov` is declared in `backend/requirements.txt`.

**Backend lint** — `backend/pyproject.toml` (`ruff`, target py312, line-length 120; E402 ignored only for `tests/conftest.py`, which must set `DATABASE_URL` before importing the app). Gate: `ruff check app tests` → *All checks passed*.

**Frontend lint** — `oxlint src` via `npm run lint` → 0 errors, 0 warnings.

**Frontend** — `frontend/vite.config.ts`
```ts
coverage: {
  provider: 'v8',
  reporter: ['text', 'lcov'],
  include: ['src/**/*.{ts,tsx}'],
  exclude: ['src/main.tsx', 'src/test/**', 'src/vite-env.d.ts'],
}
```
`@vitest/coverage-v8` is declared in `frontend/package.json`, with `npm run test:coverage`.

## 5. Test Isolation

- `backend/tests/conftest.py` creates a **temporary SQLite database per module**, seeds it
  deterministically, and overrides the `get_db` dependency.
- The bootstrap engine is redirected to a temp directory **before** the app import, so
  running the suite can never create `zeroout.db` in the repository (asserted by
  `test_repository_ships_no_secrets_or_databases`).
- The rate limiter is disabled for all tests except the dedicated 429 test, preventing
  cross-test throttling.
- Frontend tests use `jsdom`, a stubbed `localStorage`, a `ResizeObserver` shim, and
  `vi.spyOn` on the axios instance — no network access.
- `backend/app/main.py` pre-builds the OpenAPI schema at import (`app.openapi()`), so every
  route dependant is constructed single-threaded at startup instead of lazily in request
  worker threads. The backend suite therefore records **0 warnings** on a fresh clone
  without `frontend/dist` (all 178 tests pass with no `warnings summary`).

## 6. Continuous Integration

`.github/workflows/ci.yml` runs on every push and pull request:

```
backend  : python 3.12 → pip install -r backend/requirements.txt
           → ruff check app tests
           → pytest -v --cov=app --cov-report=term-missing --cov-report=xml
frontend : node 22 → npm ci
           → npm run lint (oxlint)
           → npx tsc --noEmit
           → npm run test:coverage
           → npm run build
```

The workflow fails on any lint error, test failure, any TypeScript error, or any build error.
