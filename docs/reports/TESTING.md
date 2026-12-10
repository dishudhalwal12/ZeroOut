# Testing & Quality Gates

Every number in this document was produced by running the commands shown, in this
repository, at the commit being evaluated.

---

## 1. Summary Scorecard

| Suite | Command | Result | Coverage |
|---|---|---|---|
| Backend (pytest) | `cd backend && PYTHONDONTWRITEBYTECODE=1 pytest -v --cov=app --cov-branch --cov-report=term-missing --cov-report=xml:coverage.xml` | **328 passed, 0 failed, 2 skipped** (46.85 s final run, zero warnings; the 2 skips are the PostgreSQL-gated tests, verified passing locally against PostgreSQL 16 via Docker with `TEST_DATABASE_URL`) | **98.27 %** statements (`coverage.xml`: 4,948 lines covered / 5,035 valid, line-rate 0.9827, 87 missed) / **90.97 %** branches (`coverage.xml`: 1,028 branches covered / 1,130 valid, branch-rate 0.9097); combined 97 % |
| Frontend (vitest) | `cd frontend && npm run test:coverage` | **129 passed, 0 failed** (16 files, zero stderr) | **98.72 %** statements / **90.67 %** branches / **81.62 %** funcs |
| Backend lint | `cd backend && ruff check app tests` | **All checks passed** (0 errors) | — |
| Backend type check | `cd backend && mypy app` | **Success: no issues found in 89 source files** (strict: `disallow_untyped_defs`, `check_untyped_defs`, `disallow_any_generics`, `warn_return_any`, `warn_unused_ignores`; config in `backend/pyproject.toml`) | — |
| Frontend lint | `cd frontend && npm run lint` (oxlint) | **0 errors, 0 warnings** (exit 0) | — |
| Type check | `cd frontend && npx tsc --noEmit` | **0 errors** (strict + `noUnusedLocals` + `noUnusedParameters`) | — |
| Production build | `cd frontend && npm run build` | **✓ Vite phase 1.12 s; 0 bytes of stderr** (two upstream zod comment-position notices filtered in `vite.config.ts`); 20 JS chunks, 301,942 gzip bytes (`gzip -c dist/assets/*.js | wc -c`) | — |
| Playwright E2E | `npx playwright test` (repo root) | **4 passed** (Chromium, local run: full workflow with API-verified stock increases + real-browser axe audit incl. color-contrast on 6 routes `/login`, `/`, `/predictions`, `/expiry`, `/redistribution`, `/assistant`) | — |
| PostgreSQL CI job | `alembic upgrade head` + `alembic check` + `pytest tests/test_postgres_integration.py` (CI service `postgres:16-alpine`) | **2 passed** against local PostgreSQL 16 (Docker) with `TEST_DATABASE_URL` (schema/rollback + concurrent-transfer lock); locally skipped without the env var (2 skipped above) | — |
| Dependencies audit | `npm audit --omit=dev` / `npm audit` | **Production: 0 vulnerabilities (exit 0). Full: 2 moderate (exit 1)** — the `vitest`/`@vitest/coverage-v8` version-range entries for GHSA-82fw-gwwq-j7x9; resolved `@vitest/mocker` (4.1.12), `tinypool` (2.2.0), `glob` (14.0.9) and `minimatch` (11.0.12) are patched via `package.json` overrides on the clean non-breaking vitest 3.2.7 line (vitest 4/5 changed v8 statement accounting to 82.25 % and introduced jsdom uncaught-error reporting, so 3.2.7 + overrides is retained) | — |
| **Total automated tests** | | **457 passed locally** (328 backend + 129 frontend), plus 2 PostgreSQL-gated tests (passing with `TEST_DATABASE_URL`) and 4 Playwright E2E tests in their own harness | |

## 2. Backend Suite (330 collected: 328 passed + 2 PostgreSQL-gated skips locally)

| File | Tests | What it proves |
|---|---|---|
| `tests/test_algorithm_edge_cases.py` | 44 (50 collected with parametrisation) | DOS/ROP edge cases (zero stock, zero demand, negative input), every risk tier, critical-medicine bonus, stockout projection with/without incoming POs, FEFO ordering, all five expiry actions, OR-Tools fallback on `INFEASIBLE` **and** on unavailability, greedy determinism, storage/expiry/same-facility exclusions, procurement math |
| `tests/test_api_features.py` | 17 | Dashboard KPIs, prediction run + risk filter, redistribution proposals, procurement approve, simulation deltas, batch CRUD **with cache-invalidation proof**, consumption history, CSV export, alert resolution, audit log, admin-only user management, facility scoping, unauthenticated rejection |
| `tests/test_security_controls.py` | 19 | Security headers on success **and** error responses, CSP scoping (incl. `style-src-attr` tightening), HSTS production-only, path-traversal unit + HTTP (`%2e%2e%2f`), cross-facility transfer **403**, safe health sanitisation, rate-limiter registry (15/20/3/10/5/10 per minute), real **429** on the 16th login, 1 MB request-body guard (413), expiry `recommended_action` exposure, grounded assistant evidence, deterministic fallback, admin reset RBAC, no secrets/databases in the repo |
| `tests/test_assistant_and_crud.py` | 10 | All six deterministic assistant intents (expiry, redistribution, procurement, surge, default-with-WHY, empty-state), medicine CRUD, invalid-payload 422, facility CRUD, inventory reserved-quantity update |
| `tests/test_api_and_security.py` | 7 | Pre-existing end-to-end workflows: RBAC, redistribution→procurement chain, transfer guards, model comparison, PO lifecycle, SPA routes, CSV/reset |
| `tests/test_algorithms.py` | 6 | Core algorithm contracts (normal/zero cases, incoming stock, FEFO categories, MIP constraints, procurement, ML baseline vs model comparison) |
| `tests/test_prediction_worker.py` | 7 | Worker lifecycle, idempotency, duplicate-job prevention, retry/terminal failure, non-blocking lifespan startup, per-scope queueing (different scope queued with own job_id, identical scope coalesced), async 202 run -> poll -> completed, scoped `/status?job_id=` -> 403 for another facility's job |
| `tests/test_security_bola.py` | 19 | BOLA/object-level authorization regressions: 403s (alert resolve, PO receive, prediction by-ID/compare, redistribution analyze, audit logs, transfer dispatch/receive), facility-less-manager fail-closed, mocked Gemini HTTP success + failure fallback, day-0 incoming PO credit, expiry-safe transfer batch merge, worker `/status` sanitization, production-secret fail-fast, versioned expiry-cache invalidation on PO receive + prediction run, bounded predictions GET |
| `tests/test_concurrency_and_pagination.py` | 19 | Transfer creation/dispatch rejecting transit+buffer/storage violations, `transportation_time_days` bound (422), procurement approve/reject 409 state guards, consumption `>0` (422) + missing-inventory 404, facility-scoped `/api/predictions/status` count, production docs gating, expiry `demand_source` (`prediction` vs `consumption_history` mean vs explicit `no_history`), assistant intent/surge grounded accuracy, Gemini ungrounded/empty fallback, deterministic Transfer -> Inventory -> MedicineBatch row-lock ordering on approve/reject/dispatch/receive + PO receipt with sequential double-operation stock invariants, bounded `limit`/`offset` pagination on suppliers/purchase-orders/users/medicines/facilities/predictions |
| `tests/test_domain_integrity.py` | 13 | Domain-integrity branches: procurement reject/suppliers/PO-list scoping + reference guards, PO-receive inventory creation, transfer proposal guards + reject-releases-reservation, destination-inventory creation on receive, inventory create/update guards, user register/update guards, facility-scoped dashboard branches, batch guards/filters, prediction status + 404 edges, assistant action branches |
| `tests/test_api_guards_and_bootstrap.py` | 18 | API-guard/bootstrap regressions: facility-scoped `last_count == persisted_predictions` on `/api/predictions/status`, the real `get_db()` generator lifecycle/close, `postgres://`/`postgresql://` URL normalization and host/CORS list parsing, malformed-hash Argon2 failure + garbage-JWT decoding, four malformed/unknown token subjects (401), inactive-user login 403, invalid-role register/update 400, facility duplicate/404 branches, medicine invalid-criticality/duplicate/404 branches, facility-scoped reports summary + CSV export, inventory reserved>total 400 + FEFO batch deduction on decrease, transfers `status` filter, simulation missing-inventory 404, bounded procurement/redistribution recommendation pagination, short/empty forecast-series helpers |
| `tests/test_auth_security.py` | 13 | Phase 1+B proofs: demo-seed policy, production bootstrap only from env (former default demo password never verifies), clean failure without `ADMIN_*`, `HttpOnly`+`SameSite=Lax` cookies, **default login/refresh JSON bodies contain neither token** (`token_type: cookie`), Bearer body only via `X-Token-Response: bearer` opt-in, refresh rotation + logout revocation (incl. Bearer-presented refresh), refresh rate limit 429, typeless/jti-less JWT -> 401, 4-char login -> 422, admin creation 12-char rule, account lockout 5 -> 429 |
| `tests/test_assistant_intent.py` | 42 | Structured intent router: 24 paraphrase cases across stockout/expiry/redistribution/procurement/surge/general intents, entity extraction against live context records (facility, medicine, surge %), typed Gemini grounding (context numbers accepted; dates/IDs/invented numbers rejected) |
| `tests/test_forecast_uncertainty.py` | 10 | 80% uncertainty band brackets the point forecast and floors at >= 0, SHA-256 forecast-cache keying by (facility, medicine, series), real feature importances (sum to 1.0, separate from rule factors) + Moving-Average lag weights, stockout band propagation (`dos_low`/`dos_high`, earliest/latest stockout dates), OR-Tools oversized-instance fallback to the FEFO allocator, version-keyed expiry cache (version bump + clear on invalidation) |
| `tests/test_postgres_integration.py` | 2 | PostgreSQL-gated (skipped without `TEST_DATABASE_URL`; both pass locally against PostgreSQL 16 via Docker and in the CI `postgres` job): Alembic-head schema (token tables, lockout/shelf-life/PO-link columns, nullable DOS) with transactional insert + rollback, and two concurrent transfer approves -> exactly one succeeds under the row lock |
| `tests/test_procurement_chain.py` | 1 | Atomic approve -> linked PurchaseOrder (`recommendation_id`, `estimated_cost`): PO count +1 with link set, re-analyze creates NO duplicate pending rec for the approved pair, PO receipt increases inventory total and batch quantity by exactly the PO quantity |
| `tests/test_hardening.py` | 7 | Production reset-demo -> 403 with users untouched, CSV formula-cell escaping (`= + - @ \t \r`), procurement officer cannot mutate inventory (403), dashboard activity audit logs hidden from facility managers, redistribution weights reject inf/NaN, simulation donor rule (MED-Y no donor / MED-X FAC-B donor), zero-demand prediction `days_of_stock is None` |
| `tests/test_trusted_hosts.py` | 2 | `render.yaml` declares `TRUSTED_HOSTS` + `ADMIN_*`; production `TrustedHostMiddleware` accepts listed host (200 `/health`) and rejects untrusted host (400) |
| `tests/test_vercel_deployment.py` | 8 | Vercel serverless proofs: `api/index.py` re-exports the FastAPI app from the repo root, `vercel.json` (Vite build/output, `maxDuration: 60`, `/api/(.*)` + `/health` + `/docs`/`/redoc`/`/openapi.json` rewrites in order, SPA fallback, immutable/no-cache headers, full security headers for `/(.*)`), root `requirements.txt` is runtime-only (mirrors `backend/requirements.txt` minus pytest/pytest-cov/ruff/mypy), `NullPool` engine under `VERCEL=1` (subprocess probe), worker `run_inline` completes without spawning a thread, `VERCEL=1` `POST /api/predictions/run` returns 200 with an already-completed DB-persisted job (no `submit`/`trigger`, no new warmup thread), the Vercel lifespan warms inline once on initial seed without `trigger`/`shutdown`, and the app import loads no numpy/sklearn/ortools/scipy (subprocess cold-start probe; ML stack lazy-loads on first use) |
| `tests/test_coverage_branches.py` | 9 | Branch-lift units for split modules: Vercel-reconcile string-default DDL, feature-row target-date branches (in-range/empty dates), all-censored empty feature matrix, empty-residual uncertainty band, short censored-series MA fallback, solver oversized/missing-module/no-solver/non-optimal failure branches, zero-quantity donor-batch exclusion |
| `tests/test_coverage_lift.py` | 34 | Coverage-lift units: Vercel schema-reconcile column adds + stamp success/failure, `main.py` lifespan branches (RuntimeError re-raise, non-prod swallow, prod re-raise, Vercel inline-warmup failure/skip, non-Vercel trigger), integrity-handler 422, health 503, favicon/root/SPA static handlers, prediction `_parse_feature_importances`/`_persist_job_outcome`/status-404/inline-500/runner-callbacks, worker job-list/eviction/record-guards/callback-failure/queued-job/stopped-retry, assistant shortage filtering + expiry entity filtering + typed-number collection + Gemini HTTP/malformed fallbacks, transfer-service guard branches, `can_store` matrix, procurement MOQ/pack sizing, bounded reports/alerts limits |
| `tests/test_auth_session_demo_gate.py` | 8 | Session probe (`GET /api/auth/session` always 200, `demo_enabled` + `demo_roles` flags, no `zeroout_session` cookie), server-gated `POST /api/auth/demo-login` (404 when demo login off; httpOnly cookies, no password in flight when on; in production `system_admin`/`network_admin` always 403 and only scoped roles may demo-login when `ALLOW_PUBLIC_DEMO_LOGIN=true`), and the `must_change_password` gate end-to-end (403 `Password change required` on `/api/dashboard/summary` until `POST /api/auth/change-password`, then 200) |
| `tests/test_procurement_scoring.py` | 9 | Multi-criteria supplier scoring (default weights pick the balanced supplier; lead-only/price-only/reliability-only weight flips; MOQ fit; zero-weight rejection; transparent rationale) and OR-Tools sensitivity (prohibitive transport weight ships near-donor only; prohibitive unmet-demand weight fulfills from both donors) |

### Coverage by module (backend, combined 97 % — authoritative `coverage.xml` root: 4,948/5,035 lines = 98.27 %, 1,028/1,130 branches = 90.97 %)

Final `pytest -v --cov=app --cov-branch --cov-report=term-missing` run (no `frontend/dist` present, as in a fresh clone), per-module combined `Cover`:

| Module | Cover | Module | Cover |
|---|---|---|---|
| `app/__init__.py` | 100 % | `app/algorithms/__init__.py` | 100 % |
| `app/algorithms/_plan_types.py` | 100 % | `app/algorithms/_solver.py` | 97 % |
| `app/algorithms/expiry.py` | 100 % | `app/algorithms/optimization.py` | 100 % |
| `app/algorithms/procurement.py` | 98 % | `app/algorithms/stockout.py` | 99 % |
| `app/api/__init__.py` | 100 % | `app/api/assistant.py` | 100 % |
| `app/api/auth.py` | 100 % | `app/api/auth_helpers.py` | 100 % |
| `app/api/batches.py` | 100 % | `app/api/dashboard.py` | 100 % |
| `app/api/dependencies.py` | 100 % | `app/api/facilities.py` | 100 % |
| `app/api/inventory.py` | 100 % | `app/api/medicines.py` | 100 % |
| `app/api/predictions.py` | 100 % | `app/api/procurement.py` | 100 % |
| `app/api/redistribution.py` | 100 % | `app/api/reports.py` | 93 % |
| `app/api/simulation.py` | 100 % | `app/api/transfers.py` | 100 % |
| `app/core/__init__.py` | 100 % | `app/core/body_guard.py` | 93 % |
| `app/core/config.py` | 95 % | `app/core/permissions.py` | 90 % |
| `app/core/security.py` | 96 % | `app/database/__init__.py` | 100 % |
| `app/database/base.py` | 100 % | `app/database/reconcile.py` | 97 % |
| `app/database/session.py` | 91 % | `app/main.py` | 95 % |
| `app/ml/__init__.py` | 100 % | `app/ml/features.py` | 98 % |
| `app/ml/forecasting.py` | 98 % | `app/models/__init__.py` | 100 % |
| `app/models/models.py` | 100 % | `app/models/security_models.py` | 100 % |
| `app/schemas/__init__.py` | 100 % | `app/schemas/assistant.py` | 100 % |
| `app/schemas/auth.py` | 97 % | `app/schemas/dashboard.py` | 100 % |
| `app/schemas/facilities.py` | 100 % | `app/schemas/inventory.py` | 100 % |
| `app/schemas/medicines.py` | 100 % | `app/schemas/predictions.py` | 100 % |
| `app/schemas/procurement.py` | 100 % | `app/schemas/redistribution.py` | 97 % |
| `app/schemas/reports.py` | 100 % | `app/schemas/simulation.py` | 100 % |
| `app/schemas/transfers.py` | 100 % | `app/services/__init__.py` | 100 % |
| `app/services/_common.py` | 95 % | `app/services/assistant/__init__.py` | 100 % |
| `app/services/assistant/context.py` | 100 % | `app/services/assistant/engine.py` | 98 % |
| `app/services/assistant/entities.py` | 100 % | `app/services/assistant/grounding.py` | 98 % |
| `app/services/assistant/intent.py` | 98 % | `app/services/auth_service.py` | 87 % |
| `app/services/batch_service.py` | 97 % | `app/services/dashboard_service.py` | 100 % |
| `app/services/expiry_service.py` | 99 % | `app/services/facility_service.py` | 100 % |
| `app/services/inventory_service.py` | 97 % | `app/services/medicine_service.py` | 100 % |
| `app/services/prediction_execution.py` | 98 % | `app/services/prediction_job_types.py` | 100 % |
| `app/services/prediction_jobs_service.py` | 98 % | `app/services/prediction_worker.py` | 98 % |
| `app/services/predictions_queries.py` | 100 % | `app/services/predictions_service.py` | 97 % |
| `app/services/procurement_commands.py` | 89 % | `app/services/procurement_service.py` | 89 % |
| `app/services/redistribution_service.py` | 90 % | `app/services/report_service.py` | 100 % |
| `app/services/serializers.py` | 99 % | `app/services/simulation_service.py` | 93 % |
| `app/services/transfer_queries.py` | 100 % | `app/services/transfer_service.py` | 95 % |
| `app/services/transfer_validation.py` | 100 % | `app/utils/__init__.py` | 100 % |
| `app/utils/audit.py` | 100 % | `app/utils/queries.py` | 100 % |
| `app/utils/seed.py` | 98 % | `app/utils/seed_catalog.py` | 99 % |
| `app/utils/seed_consumption.py` | 100 % | | |

Statement/branch detail per module is printed by `pytest --cov-branch --cov-report=term-missing`. The uncovered remainder is concentrated in the cookie/refresh/logout branches of `api/auth.py`, the Vercel schema-reconcile default-literal branches and production-only middleware wiring of `main.py`, and a few defensive guard branches in the transfer/assistant services.

## 3. Frontend Suite (127 tests)

| File | Tests | What it proves |
|---|---|---|
| `src/test/App.test.tsx` | 9 | Demo-login (server-gated) + login error banner, UI primitives, layout navigation, AI assistant response, simulation what-if, transfers/procurement rendering, dashboard KPIs + warm-up banner, redistribution fallback |
| `src/test/a11y.test.tsx` | 9 | `AccessibleChart` `role="img"` + sr-only table twin, `LoadingSpinner` `role="status"`, `ConfirmDialog` ARIA + Escape + focus trap + focus restoration, skip link + `main` landmark + keyboard backdrop, mobile navigation drawer (`aria-expanded`/`aria-controls`, closed-drawer `inert` + `aria-hidden` + `max-lg:invisible`, open-drawer focus trap + background `inert` + Escape focus restore), route-transition focus moves to `<main>` with a polite page announcement |
| `src/test/a11y-pages.test.tsx` | 3 | Four dashboard charts with `role="img"` + sr-only twins, Expiry **Recommended Action** column with `scope="col"`, Assistant Decision Evidence panel |
| `src/test/pages.test.tsx` | 8 | Smoke render of Facilities, Inventory, Alerts, Reports (with two accessible charts), Medicines, Predictions, Settings, Users |
| `src/test/app-routes.test.tsx` | 4 | Real `<App/>` tree: unauthenticated redirect to Login, lazy-loaded Dashboard at `/`, lazy Predictions route, unknown-path redirect — `App.tsx` coverage 100 % |
| `src/test/redistribution-expiry-dialogs.test.tsx` | 5 | Redistribution analyze with edited weights, create-transfer-from-proposal payload, unmatched-critical → procurement navigation, analyze/create error branches |
| `src/test/expiry-dialogs.test.tsx` | 6 | Expiry FEFO badges/rationale incl. `no_history`/`consumption_history` demand-source notes, search/category filters, add-batch form (`ExpiryForm.tsx`) success/cancel/failure, dispose confirm flow |
| `src/test/shared-dialogs.test.tsx` | 2 | `ConfirmDialog` Cancel-first focus + busy-disabled confirm; Predictions compare modal Escape/Tab-trap/focus-restore |
| `src/test/interactions.test.tsx` | 6 | Facilities/Medicines create+search+delete flows, Inventory edit/save/cancel, Predictions risk filter |
| `src/test/lifecycle-interactions.test.tsx` | 11 | Predictions async-run polling + compare dialog (uncertainty band + ML drivers), Procurement approve/reject/Create-PO/receive/analyze, Transfers approve/dispatch/receive/reject via confirm dialogs, Users create, Alerts resolve, Settings demo-reset, `ErrorBoundary` fallback, cookie-session `api.ts` interceptor (refresh-on-401, redirect) + `getErrorMessage` shapes, AuthContext cookie bootstrap/logout |
| `src/test/axe-audit.test.tsx` | 16 | Automated `axe-core` audit across **all 16 pages** (Login, Dashboard, Predictions, Redistribution, Transfers, Procurement, Expiry, Simulation, Assistant, Facilities, Medicines, Inventory, Reports, Alerts, Users, Settings) failing on any `serious`/`critical` violation (canvas-dependent `color-contrast` rule disabled under jsdom; palette contrast covered by the contrast test and real-browser Playwright axe) |
| `src/test/contrast.test.ts` | 8 | Palette contrast assertions computed from `tailwind.config.js`: brand-700/800/900 + accent-700 on white, white on brand/accent, dark-sidebar pairings (emerald-100 on brand-900, slate-300 on brand-800), dark focus rings, slate input borders, and Medium risk fill amber-700 `#b45309` on white (5.02:1) — all claimed pairings >= 4.5:1 (focus rings >= 3:1 on dark) |
| `src/test/ui-behaviors.test.tsx` | 9 | `ConfirmDialog` busy guard (Escape, backdrop click and empty Tab-trap all ignored while busy; dismissal works after `busy` clears), LoginPage skip link + `<main id="main-content">` landmark + successful sign-in (memory-only session; nothing written to Web Storage) + `aria-invalid`/`aria-describedby` field-error association, Reports CSV export success (blob anchor) / export-failure banner / summary-failure empty charts, Simulation all-override run with both redistribution branches, null-stockout rendering and Reset Scenario, simulation-failure banner, forced password-change gate unlock flow, WCAG 2.2 target-size assertion (small `Button` carries `min-h-[32px] min-w-[32px]`) |
| `src/test/dashboard-behaviors.test.tsx` | 11 | Dashboard rich alerts/audit rows incl. unknown risk-level colour fallback, facility/window filter changes, quick-action and View-All navigation clicks, dashboard load-failure banner + dismiss, DashboardLayout open/close/backdrop/nav-link/sign-out handlers, `Dismiss error` callbacks on Alerts/Expiry/Facilities/Inventory/Medicines/Predictions/Procurement/Redistribution/Transfers/Users load failures, login and settings-reset failure dismissals, Assistant form typing/submit and failure dismiss, AccessibleChart visible data-table disclosure toggle, badge semantic icons |
| `src/test/predictions-auth-branches.test.tsx` | 10 | PredictionsPage branch coverage: null-DOS/band rendering, DOS-range variants, code search + empty state, compare failure/dismiss, modal backdrop vs inner-click, polling through running status, refetch-fallback count, run failure, query-error dismiss — lifts PredictionsPage branch to 97.18 % |
| `src/test/auth-branches.test.tsx` | 12 | AuthContext branch coverage: malformed session payload, invalid session user shape, session-probe restore (memory-only, nothing persisted to Web Storage), string/401 probe rejections, cancelled-probe after unmount, login/logout failure paths, `useAuth` outside provider — AuthContext branch 100 % |

Frontend coverage by file (v8, final run — statements / branches / funcs verbatim):

| File | Stmts | Branch | Funcs |
|---|---|---|---|
| All files | 98.72 % | 90.67 % | 81.62 % |
| `src/App.tsx` | 100 % | 100 % | 100 % |
| `src/components/ErrorBoundary.tsx` | 100 % | 100 % | 80 % |
| `src/components/UI.tsx` | 100 % | 98.07 % | 100 % |
| `src/contexts/AuthContext.tsx` | 100 % | 100 % | 100 % |
| `src/hooks/useAccessibleDialog.ts` | 100 % | 92.3 % | 100 % |
| `src/hooks/useQueryResource.ts` | 95.83 % | 84.61 % | 100 % |
| `src/layouts/DashboardLayout.tsx` | 99.53 % | 92.5 % | 71.42 % |
| `src/pages/AlertsPage.tsx` | 97.05 % | 86.36 % | 66.66 % |
| `src/pages/AssistantPage.tsx` | 100 % | 87.5 % | 100 % |
| `src/pages/DashboardPage.tsx` | 100 % | 97.36 % | 83.33 % |
| `src/components/dashboard/*` | 100 % | 92.59–100 % | 100 % |
| `src/components/ChangePasswordGate.tsx` | 91.45 % | 58.33 % | 71.42 % |
| `src/pages/ExpiryForm.tsx` | 100 % | 100 % | 100 % |
| `src/pages/ExpiryPage.tsx` | 99.61 % | 97.1 % | 76.92 % |
| `src/pages/FacilitiesPage.tsx` | 99.23 % | 89.47 % | 55 % |
| `src/pages/InventoryPage.tsx` | 97.22 % | 79.31 % | 70 % |
| `src/pages/LoginPage.tsx` | 97.9 % | 88.46 % | 100 % |
| `src/pages/MedicinesPage.tsx` | 97.27 % | 77.77 % | 55 % |
| `src/pages/PredictionsPage.tsx` | 100 % | 97.29 % | 90 % |
| `src/pages/predictionTypes.ts` | 100 % | 100 % | 100 % |
| `src/pages/ProcurementPage.tsx` | 96.88 % | 82.35 % | 78.57 % |
| `src/pages/RedistributionPage.tsx` | 100 % | 94.59 % | 81.81 % |
| `src/pages/ReportsPage.tsx` | 100 % | 92.59 % | 50 % |
| `src/pages/SettingsPage.tsx` | 100 % | 100 % | 66.66 % |
| `src/pages/SimulationPage.tsx` | 98.41 % | 93.18 % | 90.9 % |
| `src/pages/TransfersPage.tsx` | 98.86 % | 87.5 % | 72.72 % |
| `src/pages/UsersPage.tsx` | 96.87 % | 73.07 % | 63.63 % |
| `src/services/api.ts` | 93.87 % | 78.57 % | 66.66 % |

Test execution is warning-free (0 bytes on stderr in the final run): shared `renderPage` helpers flush effects inside `act(...)`, `ResponsiveContainer` is mocked to a fixed 600×400 box in `src/test/setup.ts`, React Router v7 enables its future behaviours by default (zero future-flag warnings), the 401-interceptor test stubs `window.location` and the refresh call, the session-bootstrap probe (`GET /api/auth/session`, always HTTP 200 — no JS-readable cookies, no 401 noise on /login) only fires when no profile is cached, and axe's canvas measurement is stubbed in `axe-audit.test.tsx`. API mocks use the typed `mockApiResponse` factory in `src/test/factories.ts` (no unsafe casts).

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

**Backend types** — `backend/pyproject.toml` `[tool.mypy]` (`python_version=3.12`, `check_untyped_defs`, `disallow_any_generics`, `warn_return_any`, `warn_redundant_casts`, `warn_unused_ignores`, `strict_equality`, `no_implicit_optional`, `ignore_missing_imports` for untyped OR-Tools/scikit-learn). Gate: `mypy app` → *Success: no issues found in 89 source files* (strict: `disallow_untyped_defs` enabled).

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
  without `frontend/dist` (all 326 backend tests pass with no `warnings summary`; the 2 PostgreSQL-gated tests report as skipped without `TEST_DATABASE_URL` and pass against local PostgreSQL 16).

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
