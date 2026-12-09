# Testing & Quality Gates

Every number in this document was produced by running the commands shown, in this
repository, at the commit being evaluated.

---

## 1. Summary Scorecard

| Suite | Command | Result | Coverage |
|---|---|---|---|
| Backend (pytest) | `cd backend && pytest -v --cov=app` | **110 passed, 0 failed** (33.9 s) | **91 %** statements (2 728 stmts, 243 missed) |
| Frontend (vitest) | `cd frontend && npm run test:coverage` | **25 passed, 0 failed** (4 files) | **63.96 %** statements / 62.92 % branches |
| Type check | `cd frontend && npx tsc --noEmit` | **0 errors** (strict + `noUnusedLocals` + `noUnusedParameters`) | — |
| Production build | `cd frontend && npm run build` | **✓ built in ~0.9 s** (928–934 ms across runs) | — |
| **Total automated tests** | | **135** | |

## 2. Backend Suite (110 tests)

| File | Tests | What it proves |
|---|---|---|
| `tests/test_algorithm_edge_cases.py` | 43 (49 collected with parametrisation) | DOS/ROP edge cases (zero stock, zero demand, negative input), every risk tier, critical-medicine bonus, stockout projection with/without incoming POs, FEFO ordering, all five expiry actions, OR-Tools fallback on `INFEASIBLE` **and** on unavailability, greedy determinism, storage/expiry/same-facility exclusions, procurement math |
| `tests/test_api_features.py` | 17 | Dashboard KPIs, prediction run + risk filter, redistribution proposals, procurement approve, simulation deltas, batch CRUD **with cache-invalidation proof**, consumption history, CSV export, alert resolution, audit log, admin-only user management, facility scoping, unauthenticated rejection |
| `tests/test_security_controls.py` | 17 | Security headers on success **and** error responses, CSP scoping, HSTS production-only, path-traversal unit + HTTP (`%2e%2e%2f`), cross-facility transfer **403**, CWE-209 health sanitisation, rate-limiter registry (15/20/3 per minute), real **429** on the 16th login, expiry `recommended_action` exposure, grounded assistant evidence, deterministic fallback, admin reset RBAC, no secrets/databases in the repo |
| `tests/test_assistant_and_crud.py` | 10 | All six deterministic assistant intents (expiry, redistribution, procurement, surge, default-with-WHY, empty-state), medicine CRUD, invalid-payload 422, facility CRUD, inventory reserved-quantity update |
| `tests/test_api_and_security.py` | 7 | Pre-existing end-to-end workflows: RBAC, redistribution→procurement chain, transfer guards, model comparison, PO lifecycle, SPA routes, CSV/reset |
| `tests/test_algorithms.py` | 6 | Core algorithm contracts (normal/zero cases, incoming stock, FEFO categories, MIP constraints, procurement, ML baseline vs model comparison) |
| `tests/test_prediction_worker.py` | 4 | Worker lifecycle, idempotency, duplicate-job prevention, retry/terminal failure, non-blocking lifespan startup |

### Coverage by module (backend, 91 % total)

| Module | Cover | Module | Cover |
|---|---|---|---|
| `algorithms/expiry.py` | 100 % | `api/predictions.py` | 82 % |
| `algorithms/procurement.py` | 100 % | `api/dashboard.py` | 88 % |
| `algorithms/stockout.py` | 100 % | `api/redistribution.py` | 96 % |
| `algorithms/optimization.py` | 97 % | `api/transfers.py` | 94 % |
| `api/assistant.py` | 100 % | `api/inventory.py` | 72 % |
| `api/reports.py` | 100 % | `api/procurement.py` | 68 % |
| `models/models.py` | 100 % | `services/intelligence_service.py` | 92 % |
| `schemas/schemas.py` | 100 % | `services/prediction_worker.py` | 99 % |
| `utils/seed.py` | 100 % | `services/assistant_service.py` | 65 % |
| `main.py` | 91 % | `services/transfer_service.py` | 71 % |

## 3. Frontend Suite (25 tests)

| File | Tests | What it proves |
|---|---|---|
| `src/test/App.test.tsx` | 9 | Login quick-fill + error banner, UI primitives, layout navigation, AI assistant response, simulation what-if, transfers/procurement rendering, dashboard KPIs + warm-up banner, redistribution fallback |
| `src/test/a11y.test.tsx` | 8 | `AccessibleChart` `role="img"` + sr-only table twin, `LoadingSpinner` `role="status"`, `ConfirmDialog` ARIA + Escape + focus trap + focus restoration, skip link + `main` landmark + keyboard backdrop, four dashboard charts with `role="img"`, Expiry **Recommended Action** column with `scope="col"`, Assistant Decision Evidence panel |
| `src/test/pages.test.tsx` | 8 | Smoke render of Facilities, Inventory, Alerts, Reports (with two accessible charts), Medicines, Predictions, Settings, Users |

## 4. Coverage Configuration (reproducible)

**Backend** — `backend/pytest.ini`
```ini
[pytest]
pythonpath = .
testpaths = tests
addopts = --cov=app --cov-report=term-missing --cov-report=xml:coverage.xml
```
`pytest-cov` is declared in `backend/requirements.txt`.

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
           → pytest -v --cov=app --cov-report=term-missing --cov-report=xml
frontend : node 20 → npm ci
           → npx tsc --noEmit
           → npm run test:coverage
           → npm run build
```

The workflow fails on any test failure, any TypeScript error, or any build error.
