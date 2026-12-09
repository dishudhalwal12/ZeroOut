# Testing & Quality Gates

Every number in this document was produced by running the commands shown, in this
repository, at the commit being evaluated.

---

## 1. Summary Scorecard

| Suite | Command | Result | Coverage |
|---|---|---|---|
| Backend (pytest) | `cd backend && pytest -v --cov=app` | **142 passed, 0 failed** (56.43 s final run) | **96 %** statements (2 825 stmts, 99 missed = 96.49 %) |
| Frontend (vitest) | `cd frontend && npm run test:coverage` | **46 passed, 0 failed** (5 files) | **91.02 %** statements / 74.84 % branches |
| Backend lint | `cd backend && ruff check app tests` | **All checks passed** (0 errors) | — |
| Frontend lint | `cd frontend && npm run lint` (oxlint) | **0 errors, 0 warnings** (exit 0) | — |
| Type check | `cd frontend && npx tsc --noEmit` | **0 errors** (strict + `noUnusedLocals` + `noUnusedParameters`) | — |
| Production build | `cd frontend && npm run build` | **✓ built in 958 ms** (final measured run) | — |
| **Total automated tests** | | **188** | |

## 2. Backend Suite (142 tests)

| File | Tests | What it proves |
|---|---|---|
| `tests/test_algorithm_edge_cases.py` | 43 (49 collected with parametrisation) | DOS/ROP edge cases (zero stock, zero demand, negative input), every risk tier, critical-medicine bonus, stockout projection with/without incoming POs, FEFO ordering, all five expiry actions, OR-Tools fallback on `INFEASIBLE` **and** on unavailability, greedy determinism, storage/expiry/same-facility exclusions, procurement math |
| `tests/test_api_features.py` | 17 | Dashboard KPIs, prediction run + risk filter, redistribution proposals, procurement approve, simulation deltas, batch CRUD **with cache-invalidation proof**, consumption history, CSV export, alert resolution, audit log, admin-only user management, facility scoping, unauthenticated rejection |
| `tests/test_security_controls.py` | 17 | Security headers on success **and** error responses, CSP scoping, HSTS production-only, path-traversal unit + HTTP (`%2e%2e%2f`), cross-facility transfer **403**, CWE-209 health sanitisation, rate-limiter registry (15/20/3 per minute), real **429** on the 16th login, expiry `recommended_action` exposure, grounded assistant evidence, deterministic fallback, admin reset RBAC, no secrets/databases in the repo |
| `tests/test_assistant_and_crud.py` | 10 | All six deterministic assistant intents (expiry, redistribution, procurement, surge, default-with-WHY, empty-state), medicine CRUD, invalid-payload 422, facility CRUD, inventory reserved-quantity update |
| `tests/test_api_and_security.py` | 7 | Pre-existing end-to-end workflows: RBAC, redistribution→procurement chain, transfer guards, model comparison, PO lifecycle, SPA routes, CSV/reset |
| `tests/test_algorithms.py` | 6 | Core algorithm contracts (normal/zero cases, incoming stock, FEFO categories, MIP constraints, procurement, ML baseline vs model comparison) |
| `tests/test_prediction_worker.py` | 4 | Worker lifecycle, idempotency, duplicate-job prevention, retry/terminal failure, non-blocking lifespan startup |
| `tests/test_patch_regressions.py` | 19 | Final-patch regressions: BOLA 403s (alert resolve, PO receive, prediction by-ID/compare, redistribution analyze, audit logs, transfer dispatch/receive), facility-less-manager fail-closed, mocked Gemini HTTP success + failure fallback, day-0 incoming PO credit, expiry-safe transfer batch merge, worker `/status` sanitization, production-secret fail-fast, expiry-cache invalidation on PO receive + prediction run, bounded predictions GET |
| `tests/test_patch_coverage.py` | 13 | Branch coverage lift: procurement reject/suppliers/PO-list scoping + reference guards, PO-receive inventory creation, transfer proposal guards + reject-releases-reservation, destination-inventory creation on receive, inventory create/update guards, user register/update guards, facility-scoped dashboard branches, batch guards/filters, prediction status + 404 edges, assistant action branches |

### Coverage by module (backend, 96 % total — 2,825 statements, 99 missed)

| Module | Cover | Module | Cover |
|---|---|---|---|
| `algorithms/expiry.py` | 100 % | `api/predictions.py` | 99 % |
| `algorithms/procurement.py` | 100 % | `api/dashboard.py` | 100 % |
| `algorithms/stockout.py` | 100 % | `api/redistribution.py` | 95 % |
| `algorithms/optimization.py` | 97 % | `api/transfers.py` | 98 % |
| `api/assistant.py` | 100 % | `api/inventory.py` | 94 % |
| `api/reports.py` | 94 % | `api/procurement.py` | 99 % |
| `models/models.py` | 100 % | `services/intelligence_service.py` | 94 % |
| `schemas/schemas.py` | 100 % | `services/prediction_worker.py` | 99 % |
| `utils/seed.py` | 100 % | `services/assistant_service.py` | 100 % |
| `main.py` | 92 % | `services/transfer_service.py` | 92 % |
| `api/auth.py` | 95 % | `api/batches.py` | 99 % |
| `api/facilities.py` | 93 % | `api/medicines.py` | 90 % |
| `utils/queries.py` | 100 % | `ml/forecasting.py` | 94 % |

## 3. Frontend Suite (46 tests)

| File | Tests | What it proves |
|---|---|---|
| `src/test/App.test.tsx` | 9 | Login quick-fill + error banner, UI primitives, layout navigation, AI assistant response, simulation what-if, transfers/procurement rendering, dashboard KPIs + warm-up banner, redistribution fallback |
| `src/test/a11y.test.tsx` | 8 | `AccessibleChart` `role="img"` + sr-only table twin, `LoadingSpinner` `role="status"`, `ConfirmDialog` ARIA + Escape + focus trap + focus restoration, skip link + `main` landmark + keyboard backdrop, four dashboard charts with `role="img"`, Expiry **Recommended Action** column with `scope="col"`, Assistant Decision Evidence panel |
| `src/test/pages.test.tsx` | 8 | Smoke render of Facilities, Inventory, Alerts, Reports (with two accessible charts), Medicines, Predictions, Settings, Users |
| `src/test/app-routes.test.tsx` | 4 | Real `<App/>` tree: unauthenticated redirect to Login, lazy-loaded Dashboard at `/`, lazy Predictions route, unknown-path redirect — `App.tsx` coverage 100 % |
| `src/test/interactions.test.tsx` | 17 | Facilities/Medicines create+search+delete flows, Inventory edit/save/cancel, Predictions run+compare dialog+risk filter, Procurement approve/reject/Create-PO/receive/analyze, Transfers approve/dispatch/receive/reject via confirm dialogs, Users create, Alerts resolve, Settings demo-reset, `ErrorBoundary` fallback, `services/api.ts` interceptors + `getErrorMessage` shapes, AuthContext bootstrap/logout |

Frontend coverage highlights (v8, final run): all files **91.02 %** statements / 74.84 % branches — `App.tsx` 100 %, `ErrorBoundary.tsx` 100 %, `services/api.ts` 96.96 %, Facilities 98.41 %, Medicines 96.41 %, Inventory 96.52 %, Predictions 97.02 %, Procurement 96.77 %, Transfers 95.23 %, Users 97.81 %; lowest are RedistributionPage 56.81 % and ExpiryPage 66.33 % (batch-form flows).

## 4. Coverage Configuration (reproducible)

**Backend** — `backend/pytest.ini`
```ini
[pytest]
pythonpath = .
testpaths = tests
addopts = --cov=app --cov-report=term-missing --cov-report=xml:coverage.xml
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

## 6. Continuous Integration

`.github/workflows/ci.yml` runs on every push and pull request:

```
backend  : python 3.12 → pip install -r backend/requirements.txt
           → ruff check app tests
           → pytest -v --cov=app --cov-report=term-missing --cov-report=xml
frontend : node 20 → npm ci
           → npm run lint (oxlint)
           → npx tsc --noEmit
           → npm run test:coverage
           → npm run build
```

The workflow fails on any lint error, test failure, any TypeScript error, or any build error.
