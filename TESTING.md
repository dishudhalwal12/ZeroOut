# Testing & Quality Gates

Every number in this document was produced by running the commands shown, in this
repository, at the commit being evaluated.

---

## 1. Summary Scorecard

| Suite | Command | Result | Coverage |
|---|---|---|---|
| Backend (pytest) | `cd backend && pytest -v --cov=app --cov-branch` | **223 passed, 0 failed, 1 skipped** (74.41 s final run, zero warnings; the 1 skip is the PostgreSQL-gated test, which requires `TEST_DATABASE_URL`) | **96.67 %** statements (3,608 stmts, 120 missed) / **88.49 %** branches (860 branches, 99 partial); combined 95 % |
| Frontend (vitest) | `cd frontend && npm run test:coverage` | **84 passed, 0 failed** (9 files, zero stderr) | **98.19 %** statements / **86.78 %** branches / **79.42 %** funcs |
| Backend lint | `cd backend && ruff check app tests` | **All checks passed** (0 errors) | — |
| Backend type check | `cd backend && mypy app` | **Success: no issues found in 59 source files** (`check_untyped_defs`, `disallow_any_generics`, `warn_return_any`; config in `backend/pyproject.toml`) | — |
| Frontend lint | `cd frontend && npm run lint` (oxlint) | **0 errors, 0 warnings** (exit 0) | — |
| Type check | `cd frontend && npx tsc --noEmit` | **0 errors** (strict + `noUnusedLocals` + `noUnusedParameters`) | — |
| Production build | `cd frontend && npm run build` | **✓ Vite phase 1.13 s; full `tsc && vite build` wall 2.23 s; 0 bytes of stderr** (two upstream zod comment-position notices filtered in `vite.config.ts`) | — |
| Playwright E2E | `npx playwright test` (repo root) | **1 passed** (Chromium, local run: login -> predictions -> redistribution -> transfer approve/dispatch/receive -> procurement approve -> inventory) | — |
| PostgreSQL CI job | `alembic upgrade head` + `pytest tests/test_postgres_integration.py` (CI service `postgres:16-alpine`) | **Skipped locally** without `TEST_DATABASE_URL` (1 skipped above); wired as a dedicated CI job | — |
| Dependencies audit | `npm audit --omit=dev` / `npm audit` | **Production: 0 vulnerabilities (exit 0). Full: 2 moderate (exit 1)** — the `vitest`/`@vitest/coverage-v8` version-range entries for GHSA-82fw-gwwq-j7x9; resolved `@vitest/mocker` (4.1.12), `tinypool` (2.2.0), `glob` (14.0.9) and `minimatch` (11.0.12) are patched via `package.json` overrides on the clean non-breaking vitest 3.2.7 line (vitest 4/5 changed v8 statement accounting to 82.25 % and introduced jsdom uncaught-error reporting, so 3.2.7 + overrides is retained) | — |
| **Total automated tests** | | **307** (223 backend + 84 frontend; plus 1 Playwright E2E in its own harness and 1 PostgreSQL-gated test that runs in CI) | |

## 2. Backend Suite (224 collected: 223 passed + 1 PostgreSQL-gated skip)

| File | Tests | What it proves |
|---|---|---|
| `tests/test_algorithm_edge_cases.py` | 43 (49 collected with parametrisation) | DOS/ROP edge cases (zero stock, zero demand, negative input), every risk tier, critical-medicine bonus, stockout projection with/without incoming POs, FEFO ordering, all five expiry actions, OR-Tools fallback on `INFEASIBLE` **and** on unavailability, greedy determinism, storage/expiry/same-facility exclusions, procurement math |
| `tests/test_api_features.py` | 17 | Dashboard KPIs, prediction run + risk filter, redistribution proposals, procurement approve, simulation deltas, batch CRUD **with cache-invalidation proof**, consumption history, CSV export, alert resolution, audit log, admin-only user management, facility scoping, unauthenticated rejection |
| `tests/test_security_controls.py` | 17 | Security headers on success **and** error responses, CSP scoping, HSTS production-only, path-traversal unit + HTTP (`%2e%2e%2f`), cross-facility transfer **403**, CWE-209 health sanitisation, rate-limiter registry (15/20/3/10/5/10 per minute), real **429** on the 16th login, expiry `recommended_action` exposure, grounded assistant evidence, deterministic fallback, admin reset RBAC, no secrets/databases in the repo |
| `tests/test_assistant_and_crud.py` | 10 | All six deterministic assistant intents (expiry, redistribution, procurement, surge, default-with-WHY, empty-state), medicine CRUD, invalid-payload 422, facility CRUD, inventory reserved-quantity update |
| `tests/test_api_and_security.py` | 7 | Pre-existing end-to-end workflows: RBAC, redistribution→procurement chain, transfer guards, model comparison, PO lifecycle, SPA routes, CSV/reset |
| `tests/test_algorithms.py` | 6 | Core algorithm contracts (normal/zero cases, incoming stock, FEFO categories, MIP constraints, procurement, ML baseline vs model comparison) |
| `tests/test_prediction_worker.py` | 4 | Worker lifecycle, idempotency, duplicate-job prevention, retry/terminal failure, non-blocking lifespan startup |
| `tests/test_security_bola.py` | 19 | BOLA/object-level authorization regressions: 403s (alert resolve, PO receive, prediction by-ID/compare, redistribution analyze, audit logs, transfer dispatch/receive), facility-less-manager fail-closed, mocked Gemini HTTP success + failure fallback, day-0 incoming PO credit, expiry-safe transfer batch merge, worker `/status` sanitization, production-secret fail-fast, versioned expiry-cache invalidation on PO receive + prediction run, bounded predictions GET |
| `tests/test_concurrency_and_pagination.py` | 18 | Transfer creation/dispatch rejecting transit+buffer/storage violations, `transportation_time_days` bound (422), procurement approve/reject 409 state guards, consumption `>0` (422) + missing-inventory 404, facility-scoped `/api/predictions/status` count, production docs gating, expiry `demand_source` (`prediction` vs explicit `default_fallback`), assistant intent/surge grounded accuracy, Gemini ungrounded/empty fallback, deterministic Transfer -> Inventory -> MedicineBatch row-lock ordering on approve/reject/dispatch/receive + PO receipt with sequential double-operation stock invariants, bounded `limit`/`offset` pagination on suppliers/purchase-orders/users/medicines/facilities/predictions |
| `tests/test_domain_integrity.py` | 13 | Domain-integrity branches: procurement reject/suppliers/PO-list scoping + reference guards, PO-receive inventory creation, transfer proposal guards + reject-releases-reservation, destination-inventory creation on receive, inventory create/update guards, user register/update guards, facility-scoped dashboard branches, batch guards/filters, prediction status + 404 edges, assistant action branches |
| `tests/test_api_guards_and_bootstrap.py` | 18 | API-guard/bootstrap regressions: facility-scoped `last_count == persisted_predictions` on `/api/predictions/status`, the real `get_db()` generator lifecycle/close, `postgres://`/`postgresql://` URL normalization and host/CORS list parsing, malformed-hash Argon2 failure + garbage-JWT decoding, four malformed/unknown token subjects (401), inactive-user login 403, invalid-role register/update 400, facility duplicate/404 branches, medicine invalid-criticality/duplicate/404 branches, facility-scoped reports summary + CSV export, inventory reserved>total 400 + FEFO batch deduction on decrease, transfers `status` filter, simulation missing-inventory 404, bounded procurement/redistribution recommendation pagination, short/empty forecast-series helpers |
| `tests/test_auth_security.py` | 9 | Phase 1 proofs: demo-seed policy function, production mode without `ALLOW_DEMO_SEED` bootstraps only the env admin and never a default demo credential (the former hardcoded demo password does not verify), production without `ADMIN_*` fails cleanly, login sets `HttpOnly` + `SameSite=Lax` cookies, refresh rotation (old token -> 401) and logout revocation (refresh -> 401, revoked access `jti` -> 401 on `/me`), cookie + Bearer fallback auth, 4-character login password -> 422, System Administrator creation requires 12 characters (422), account lockout: 5 bad logins -> 429 and correct password refused while locked |
| `tests/test_assistant_intent.py` | 28 | Structured intent router: 24 paraphrase cases across stockout/expiry/redistribution/procurement/surge/general intents, entity extraction against live context records (facility, medicine, surge %), typed Gemini grounding (context numbers accepted; dates/IDs/invented numbers rejected) |
| `tests/test_forecast_uncertainty.py` | 8 | 80% uncertainty band brackets the point forecast and floors at >= 0, SHA-256 forecast-cache keying by (facility, medicine, series), real feature importances (sum to 1.0, separate from rule factors) + Moving-Average lag weights, stockout band propagation (`dos_low`/`dos_high`, earliest/latest stockout dates), OR-Tools oversized-instance fallback to the FEFO allocator, version-keyed expiry cache (version bump + clear on invalidation) |
| `tests/test_postgres_integration.py` | 1 | PostgreSQL-gated (skipped without `TEST_DATABASE_URL`): Alembic-head schema on real PostgreSQL (token tables, lockout columns, prediction uncertainty columns) and transactional insert + `SELECT ... FOR UPDATE` with rollback leaving no row. Runs in the CI `postgres` job against `postgres:16-alpine` |

### Coverage by module (backend, combined 95 % — 3,608 statements / 120 missed = 96.67 %; 860 branches / 99 partial = 88.49 %)

Final `pytest -v --cov=app --cov-branch --cov-report=term-missing` run (no `frontend/dist` present, as in a fresh clone), per-module combined `Cover`:

| Module | Cover | Module | Cover |
|---|---|---|---|
| `algorithms/expiry.py` | 100 % | `api/transfers.py` | 100 % |
| `algorithms/procurement.py` | 100 % | `core/config.py` | 100 % |
| `algorithms/stockout.py` | 99 % | `core/permissions.py` | 90 % |
| `algorithms/optimization.py` | 95 % | `core/security.py` | 91 % |
| `api/assistant.py` | 100 % | `database/session.py` | 96 % |
| `api/auth.py` | 87 % | `main.py` | 88 % |
| `api/batches.py` | 98 % | `ml/forecasting.py` | 95 % |
| `api/dashboard.py` | 100 % | `models/models.py` | 100 % |
| `api/facilities.py` | 100 % | `schemas/*` (11 domain modules) | 100 % |
| `api/inventory.py` | 97 % | `services/assistant_service.py` | 91 % |
| `api/medicines.py` | 100 % | `services/_common.py` | 90 % |
| `api/predictions.py` | 83 % | `services/expiry_service.py` | 100 % |
| `api/procurement.py` | 99 % | `services/intelligence_service.py` (facade) | 100 % |
| `api/redistribution.py` | 91 % | `services/prediction_worker.py` | 86 % |
| `api/reports.py` | 100 % | `services/predictions_service.py` | 97 % |
| `api/simulation.py` | 100 % | `services/procurement_service.py` | 93 % |
| `services/redistribution_service.py` | 96 % | `services/simulation_service.py` | 100 % |
| `services/transfer_service.py` | 86 % | `utils/queries.py` | 100 % |
| `utils/seed.py` | 99 % | `utils/audit.py` | 100 % |

Statement/branch detail per module is printed by `pytest --cov-branch --cov-report=term-missing` (e.g. `services/predictions_service.py` 90 stmts / 2 missed, 30 branches / 2 partial). The uncovered remainder is concentrated in the new cookie/refresh/logout branches of `api/auth.py`, the async-dispatch branch of `api/predictions.py`, and worker job bookkeeping.

## 3. Frontend Suite (84 tests)

| File | Tests | What it proves |
|---|---|---|
| `src/test/App.test.tsx` | 9 | Login quick-fill + error banner, UI primitives, layout navigation, AI assistant response, simulation what-if, transfers/procurement rendering, dashboard KPIs + warm-up banner, redistribution fallback |
| `src/test/a11y.test.tsx` | 11 | `AccessibleChart` `role="img"` + sr-only table twin, `LoadingSpinner` `role="status"`, `ConfirmDialog` ARIA + Escape + focus trap + focus restoration, skip link + `main` landmark + keyboard backdrop, mobile navigation drawer (`aria-expanded`/`aria-controls`, closed-drawer `inert` + `aria-hidden` + `max-lg:invisible`, open-drawer focus trap + background `inert` + Escape focus restore), four dashboard charts with `role="img"`, Expiry **Recommended Action** column with `scope="col"`, Assistant Decision Evidence panel |
| `src/test/pages.test.tsx` | 8 | Smoke render of Facilities, Inventory, Alerts, Reports (with two accessible charts), Medicines, Predictions, Settings, Users |
| `src/test/app-routes.test.tsx` | 4 | Real `<App/>` tree: unauthenticated redirect to Login, lazy-loaded Dashboard at `/`, lazy Predictions route, unknown-path redirect — `App.tsx` coverage 100 % |
| `src/test/redistribution-expiry-dialogs.test.tsx` | 13 | Redistribution analyze with edited weights, create-transfer-from-proposal payload, unmatched-critical → procurement navigation, analyze/create/load error branches; Expiry FEFO badges/rationale incl. `default_fallback` note, search/category filters, add-batch form success/cancel/failure, dispose confirm flow; `ConfirmDialog` Cancel-first focus + busy-disabled confirm; Predictions compare modal Escape/Tab-trap/focus-restore |
| `src/test/interactions.test.tsx` | 17 | Facilities/Medicines create+search+delete flows, Inventory edit/save/cancel, Predictions async-run polling + compare dialog (uncertainty band + ML drivers) + risk filter, Procurement approve/reject/Create-PO/receive/analyze, Transfers approve/dispatch/receive/reject via confirm dialogs, Users create, Alerts resolve, Settings demo-reset, `ErrorBoundary` fallback, cookie-session `api.ts` interceptor (refresh-on-401, redirect) + `getErrorMessage` shapes, AuthContext cookie bootstrap/logout |
| `src/test/axe-audit.test.tsx` | 5 | Automated `axe-core` audit across Login, Alerts, Reports, Settings and Predictions pages failing on any `serious`/`critical` violation (canvas-dependent `color-contrast` rule disabled under jsdom; palette contrast covered by the contrast test) |
| `src/test/contrast.test.ts` | 2 | Palette contrast assertions computed from `tailwind.config.js`: `brand-700` (`#047857`) >= 4.5:1 on white for focus rings; `brand-600` documented below 4.5:1 |
| `src/test/coverage-lift.test.tsx` | 15 | Final-fix regressions: `ConfirmDialog` busy guard (Escape, backdrop click and empty Tab-trap all ignored while busy; dismissal works after `busy` clears), LoginPage skip link + `<main id="main-content">` landmark + successful sign-in (cached profile only; session lives in httpOnly cookies), Reports CSV export success (blob anchor) / export-failure banner / summary-failure empty charts, Simulation all-override run with both redistribution branches, null-stockout rendering and Reset Scenario, simulation-failure banner, Dashboard rich alerts/audit rows incl. unknown risk-level colour fallback, facility/window filter changes, quick-action and View-All navigation clicks, dashboard load-failure banner + dismiss, DashboardLayout open/close/backdrop/nav-link/sign-out handlers, `Dismiss error` callbacks on Alerts/Expiry/Facilities/Inventory/Medicines/Predictions/Procurement/Redistribution/Transfers/Users load failures, login and settings-reset failure dismissals, Assistant form typing/submit and failure dismiss |

Frontend coverage by file (v8, final run — statements / branches / funcs verbatim):

| File | Stmts | Branch | Funcs |
|---|---|---|---|
| All files | 98.19 % | 86.78 % | 79.42 % |
| `src/App.tsx` | 100 % | 88.88 % | 100 % |
| `src/components/ErrorBoundary.tsx` | 100 % | 100 % | 80 % |
| `src/components/UI.tsx` | 100 % | 97.61 % | 100 % |
| `src/contexts/AuthContext.tsx` | 88.99 % | 68.57 % | 100 % |
| `src/hooks/useAccessibleDialog.ts` | 100 % | 92.3 % | 100 % |
| `src/hooks/useQueryResource.ts` | 100 % | 66.66 % | 100 % |
| `src/layouts/DashboardLayout.tsx` | 99.41 % | 91.42 % | 71.42 % |
| `src/pages/AlertsPage.tsx` | 97.02 % | 86.36 % | 66.66 % |
| `src/pages/AssistantPage.tsx` | 100 % | 88.88 % | 100 % |
| `src/pages/DashboardPage.tsx` | 100 % | 100 % | 100 % |
| `src/pages/ExpiryPage.tsx` | 100 % | 86.76 % | 88.23 % |
| `src/pages/FacilitiesPage.tsx` | 99.23 % | 88.57 % | 57.89 % |
| `src/pages/InventoryPage.tsx` | 97.27 % | 80.76 % | 77.77 % |
| `src/pages/LoginPage.tsx` | 98.43 % | 84.61 % | 100 % |
| `src/pages/MedicinesPage.tsx` | 97.3 % | 78.78 % | 57.89 % |
| `src/pages/PredictionsPage.tsx` | 91.57 % | 70.37 % | 72.72 % |
| `src/pages/ProcurementPage.tsx` | 97.21 % | 83.33 % | 84.61 % |
| `src/pages/RedistributionPage.tsx` | 100 % | 96.66 % | 90 % |
| `src/pages/ReportsPage.tsx` | 100 % | 100 % | 50 % |
| `src/pages/SettingsPage.tsx` | 100 % | 100 % | 66.66 % |
| `src/pages/SimulationPage.tsx` | 100 % | 100 % | 90.9 % |
| `src/pages/TransfersPage.tsx` | 98.87 % | 89.65 % | 80 % |
| `src/pages/UsersPage.tsx` | 96.87 % | 73.07 % | 63.63 % |
| `src/services/api.ts` | 93.87 % | 78.57 % | 66.66 % |

Test execution is warning-free (0 bytes on stderr in the final run): shared `renderPage` helpers flush effects inside `act(...)`, `ResponsiveContainer` is mocked to a fixed 600×400 box in `src/test/setup.ts`, React Router v7 enables its future behaviours by default (zero future-flag warnings), the 401-interceptor test stubs `window.location` and the refresh call, the session-bootstrap probe only fires when the non-credential `zeroout_session` hint cookie is present (so unauthenticated renders make no network call), and axe's canvas measurement is stubbed in `axe-audit.test.tsx`. API mocks use the typed `mockApiResponse` factory in `src/test/factories.ts` (no unsafe casts).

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

**Backend types** — `backend/pyproject.toml` `[tool.mypy]` (`python_version=3.12`, `check_untyped_defs`, `disallow_any_generics`, `warn_return_any`, `warn_redundant_casts`, `warn_unused_ignores`, `strict_equality`, `no_implicit_optional`, `ignore_missing_imports` for untyped OR-Tools/scikit-learn). Gate: `mypy app` → *Success: no issues found in 59 source files*.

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
  `test_repository_ships_no_secrets_or_databases`). `tests/conftest.py` also sets an
  explicit test-only `SECRET_KEY` (the app has no hardcoded fallback) before import.
- The rate limiter is disabled for all tests except the dedicated 429 test, preventing
  cross-test throttling.
- Frontend tests use `jsdom`, a stubbed `localStorage`, a `ResizeObserver` shim, and
  `vi.spyOn` on the axios instance — no network access.
- `backend/app/main.py` pre-builds the OpenAPI schema at import (`app.openapi()`), so every
  route dependant is constructed single-threaded at startup instead of lazily in request
  worker threads. The backend suite therefore records **0 warnings** on a fresh clone
  without `frontend/dist` (all 223 backend tests pass with no `warnings summary`; the PostgreSQL-gated test reports as skipped without `TEST_DATABASE_URL`).

## 6. Continuous Integration

`.github/workflows/ci.yml` runs on every push and pull request:

```
backend  : python 3.12 → pip install -r backend/requirements.txt
           → ruff check app tests → mypy app
           → pytest -v --cov=app --cov-report=term-missing --cov-report=xml
postgres : postgres:16-alpine service → alembic upgrade head
           → pytest tests/test_postgres_integration.py (TEST_DATABASE_URL set)
frontend : node 22 → npm ci
           → npm run lint (oxlint) → npx tsc --noEmit
           → npm run test:coverage (incl. axe-core audit + contrast test)
           → npm run build
e2e      : root npm ci → npx playwright install --with-deps chromium
           → npx playwright test (backend + frontend webServers from playwright.config.ts)
hygiene  : fresh-clone size < 10 MB incl. .git; no tracked .env/*.db/node_modules/.venv/dist/coverage
```

The workflow fails on any lint error, test failure, any TypeScript error, or any build error.
