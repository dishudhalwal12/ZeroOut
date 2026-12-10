# ZeroOut

**Predictive Medicine Supply Intelligence for the Last Mile**

ZeroOut predicts essential-medicine stockouts before they happen, prevents expiry
wastage with FEFO intelligence, redistributes surplus between facilities under real
constraints, and explains every recommendation in plain language.

Built for the PromptWars × Technical Community University challenge:
*The Last-Mile Healthcare Crisis: Preventing Essential Medicine Stockouts Before They Happen.*

| | |
|---|---|
| **Stack** | React 18 + TypeScript + Vite + Tailwind · FastAPI + SQLAlchemy 2 + Pydantic v2 · PostgreSQL / SQLite · scikit-learn · Google OR-Tools |
| **Live demo** | **https://zeroout-promptwars.vercel.app** (Vercel CDN + FastAPI serverless function + Neon PostgreSQL) — sign in as Network Administrator (`network@zeroout.ai`) |
| **Tests** | **444 automated tests passing** (317 backend pytest · 127 frontend vitest) + 4 Playwright E2E · 2 PostgreSQL-gated (pass with `TEST_DATABASE_URL`) |
| **Coverage** | **97.90 %** backend statements (4,434/4,529, 95 missed) / **90.14 %** backend branches (`coverage.xml` branch-rate, 1,024/1,136) · **98.65 %** frontend statements (90.70 % branches, 78.6 % funcs) |
| **Repo size** | **< 5 MB including `.git`** (4.38 MB measured pre-commit for this change set; CI enforces < 10 MB) · single branch `main` on `origin` |
| **Data** | 100 % simulated (`seed=42`) — no patient or hospital data |

---

## System Architecture

```text
                       ┌──────────────────────────────────────────────┐
                       │              BROWSER (React 18)             │
                       │  Route-level code splitting (React.lazy)     │
                       │  ┌────────────────┐  ┌────────────────────┐  │
                       │  │ Page modules   │  │ AccessibleChart    │  │
                       │  │ (15 lazy)      │  │ role=img + sr-only │  │
                       │  └────────────────┘  └────────────────────┘  │
                       └───────────────────────┬──────────────────────┘
                                               │ HTTPS · JSON · httpOnly cookies
                                               ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                         FASTAPI APPLICATION                              │
│                                                                          │
│  Security middleware      RBAC + facility scoping       Rate limiting    │
│  (CSP, XFO, nosniff,      (4 roles, verify_facility_    (slowapi:        │
│   HSTS in prod)            access per object)            15/20/3/10/5/10 per min)│
│                                                                          │
│  ┌──────────────────────────── API ROUTERS (13) ─────────────────────┐   │
│  │ auth · facilities · medicines · inventory · batches · predictions │   │
│  │ redistribution · transfers · procurement · simulation             │   │
│  │ assistant · dashboard · reports/admin                             │   │
│  └───────────────────────────────┬───────────────────────────────────┘   │
│                                  ▼                                       │
│  ┌──────────────────────── SERVICE LAYER ────────────────────────────┐   │
│  │ predictions_service/expiry_service → forecasts,      │   │
│  │                          redistribution, procurement, simulation (version-keyed cache)       │   │
│  │ assistant_service     → grounded decision evidence + fallback     │   │
│  │ transfer_service      → propose → approve → dispatch → receive    │   │
│  │ prediction_worker     → bounded background warm-up                │   │
│  └───────────────────────────────┬───────────────────────────────────┘   │
│                                  ▼                                       │
│  ┌────────────────────── DECISION ALGORITHMS ────────────────────────┐   │
│  │ stockout.py      DOS · ROP · risk tiers · stockout projection     │   │
│  │ expiry.py        FEFO projection · quantity_at_risk · action      │   │
│  │ optimization.py  OR-Tools CBC MIP  ⟷  deterministic FEFO fallback │   │
│  │ procurement.py   purchase qty · urgency · required-by date        │   │
│  │ forecasting.py   7-day MA vs Random Forest vs Gradient Boosting   │   │
│  └───────────────────────────────┬───────────────────────────────────┘   │
└──────────────────────────────────┼───────────────────────────────────────┘
                                   ▼
        ┌──────────────────────────────────────────────────────┐
        │  PostgreSQL (prod)  /  SQLite (local + tests)        │
        │  16 tables: users · facilities · medicines ·         │
        │  inventory · medicine_batches · consumption_history ·│
        │  suppliers · purchase_orders · transfers ·           │
        │  predictions · recommendations · alerts · audit_logs │
        │  + refresh_tokens · revoked_tokens (jti store)        │
        └──────────────────────────────────────────────────────┘
```

---

## 1. Chosen Vertical

**Healthcare supply-chain intelligence — last-mile essential-medicine availability.**

The target users are the people who actually decide stock movements:

| User | Decision they own |
|---|---|
| Facility Manager | What to dispense first, when to raise a transfer, when to escalate |
| Network / System Administrator | Which facility gets surplus, which transfer to approve |
| Procurement Officer | What to buy, how much, and by when |

The unit of analysis is **batch-level**, not aggregate: the same medicine at the same
facility can have one batch expiring in nine days and another in nine months, and the
correct action differs for each. Feature traceability is documented in
[`PROBLEM_ALIGNMENT.md`](PROBLEM_ALIGNMENT.md).

## 2. Approach & Logic

### 2.1 Design principles

1. **Deterministic core, AI on the edges.** Every number the system commits to —
   days of stock, reorder point, transfer quantity, purchase quantity, expiry action —
   is produced by pure, testable algorithms. The optional LLM only *narrates* those numbers,
   and its output is context-grounded with structured database evidence plus a post-generation
   **typed-field** grounding check (only whitelisted numeric context fields may ground a claim)
   that falls back to the deterministic template when ungrounded. User questions are routed by a
   deterministic weighted **Intent classifier** (stockout / expiry / redistribution / procurement /
   surge-simulation / general) with facility/medicine entity extraction against live records.
2. **Batch-level truth.** Expiry intelligence operates on `medicine_batches`, so
   wastage risk is computed per batch, not per medicine.
3. **Constraints before optimisation.** A transfer is only considered between facilities
   that share storage requirements, whose batch survives `transit + usage buffer`, and
   where the donor keeps its safety stock plus a seven-day reserve. The solver optimises
   *within* a feasible set that already encodes the clinical rules.
4. **Explainability is a first-class output.** Risk rows carry `contributing_factors`;
   expiry rows carry `action_rationale`; transfer proposals carry `reason` and
   `expected_benefit`; the assistant renders them as decision evidence.
5. **Fail safe, never fail empty.** If OR-Tools is unavailable or the MIP is infeasible,
   a deterministic FEFO-then-distance plan is produced instead.

### 2.2 Algorithmic logic

**Stockout** (`backend/app/algorithms/stockout.py`)

```
DOS          = usable_stock / average_daily_demand
ROP          = average_daily_demand × lead_time_days + safety_stock
Critical     : usable_stock == 0, or DOS ≤ 3 (+1 for Critical medicines),
               or DOS < 0.5 × lead_time
High         : DOS ≤ lead_time (+1 for Critical) or usable_stock ≤ safety_stock
Medium       : DOS ≤ lead_time + 7 or usable_stock ≤ reorder_point
Low          : otherwise
Stockout day : walk the daily balance forward (≤180 d) crediting confirmed POs
```

**Expiry** (`backend/app/algorithms/expiry.py`)

```
Sort batches by expiry (FEFO). For each batch:
  expected_consumed = min(quantity, remaining simulated demand before expiry)
  quantity_at_risk  = quantity − expected_consumed
Action:
  expired                      → DISPOSE_EXPIRED
  1–15 d, at_risk > 0          → URGENT_REDISTRIBUTE
  1–15 d, at_risk == 0         → PRIORITIZE_FEFO_DISPENSE
  16–45 d                      → PRIORITIZE_FEFO_DISPENSE
  > 45 d, at_risk > 0          → REDUCE_REORDER_AND_MONITOR
  > 45 d, at_risk == 0         → SAFE_HOLD
```

**Redistribution** (`backend/app/algorithms/optimization.py`) — CBC mixed-integer
program minimising

```
Σ w_unmet · unmet_r  +  Σ w_transport · (distance/100) · x  −  Σ w_expiry · urgency · x
```

subject to: donor surplus ≤ eligible surplus, batch capacity, receiver balance,
storage compatibility, and `days_to_expiry > transit_days + 7` (never ship stock that
would expire in transit or immediately on arrival).

**Procurement** (`backend/app/algorithms/procurement.py`)

```
qty = max(0, daily_demand × planning_period + safety_stock
             − usable_stock − confirmed_incoming − planned_redistribution)
required_by = predicted_stockout_date − lead_time
```

**Forecasting** (`backend/app/ml/forecasting.py`) — three candidates (7-day moving
average, Random Forest, Gradient Boosting) on lag/rolling features, validated on a
**chronological** 80/20 split (no shuffling), selecting the lowest validation RMSE. With
fewer than 21 observations the system transparently falls back to the moving average and
says so in `confidence_note`. Every forecast also carries an **80% empirical residual
uncertainty band** (`demand_low`/`demand_high`, floored at >= 0) propagated into
`dos_low`/`dos_high` and earliest/latest stockout dates, plus the winning model's **real
feature importances** exposed separately from the rule-based `contributing_factors`.

### 2.3 Model Card & Backtest

*Simulated-data disclosure: all training/backtest data is synthetic, generated by
`backend/app/utils/seed.py` with `seed=42` (12 facilities, 32 medicines, 180-day histories
for primary pairs, 45-day for others). No patient or hospital operational data is used.*

| Item | Detail |
|---|---|
| Features (19) | lags `1/2/3/7/14/21`, rolling mean/std `7d/14d/28d`, momentum `7d-vs-14d`/`7d-vs-28d`, outbreak acceleration, cyclical `sin/cos` day-of-week + day-of-year, `trend_index`; stockout-censored target days are excluded from training rows |
| Random Forest | `n_estimators=16, max_depth=5, min_samples_leaf=2, random_state=42, n_jobs=1` |
| Gradient Boosting | `n_estimators=20, max_depth=3, learning_rate=0.15, subsample=0.9, random_state=42` |
| Moving Average fallback | Explicit lag weights: `roll7_mean = 1.0`, all other features `0.0` (< 35 observations) |
| Selection | Lowest RMSE on a chronological 80/20 holdout (no shuffling) |
| Uncertainty | 80% empirical residual interval (10th/90th percentile of holdout residuals) around the point forecast, floored at >= 0 |
| Cache | SHA-256 of `(facility_id, medicine_id, end_date, censored_flags, consumption_series)` — unchanged histories never retrain |

Chronological backtest gate (`backend/scripts/backtest_gate.py`, wired into CI and
reproduced identically on re-run): one-step-ahead origins at 70%/80%/90% of each
series across the seeded network (353 pairs evaluated, 694 origins, 78
stockout-censored targets skipped). Internal 80/20 holdout aggregates over 674
forecasts per model, plus the external one-step gate:

| Model | Internal MAE | Internal RMSE |
|---|---:|---:|
| Moving Average (Baseline) | 2.7556 | 3.0198 |
| Random Forest Regressor | 2.4033 | 2.6261 |
| Gradient Boosting Regressor | 1.9511 | 2.1947 |

| External one-step strategy | MAE | RMSE |
|---|---:|---:|
| Selected strategy (internal selection) | 2.1989 | **3.5766** |
| 7-day Moving Average baseline | 2.8024 | 4.1987 |

Selected strategy wins on 231/353 pairs (65.4%) with a 14.8% aggregate RMSE
margin over the 7-day moving average (3.5766 < 4.1987); both RF and GB also beat
the baseline on internal holdout RMSE — `backtest_gate.py` fails CI otherwise.
Measured cold-cache full-network refresh is 3109.1 ms for all 356 pairs
(`backend/scripts/smoke_bench.py`); cache hits are ~0 ms.

## 3. How It Works

### 3.1 End-to-end workflow

```
1  Seed / ingest        12 facilities, 32 medicines, batch inventory, 180-day history for primary pairs (45-day for others)
                        └─ utils/seed.py (deterministic, idempotent)

2  Predict              POST /api/predictions/run  (DB-persisted job: 202 + job id locally, 200 completed inline on Vercel; UI polls /status)
                        forecasting → demand ± 80% band; stockout → DOS range, ROP, risk, date range
                        └─ persists Prediction + raises Alert for Critical/High

3  See risk             Dashboard + Predictions pages
                        Why: contributing_factors rendered on every row

4  Prevent expiry       Expiry page → FEFO table with Recommended Action + rationale
                        URGENT_REDISTRIBUTE / PRIORITIZE_FEFO / REDUCE_REORDER / …

5  Rebalance            POST /api/redistribution/analyze
                        MIP matches donor batches to shortage facilities
                        → proposal cards with distance, transit days, expiry validation

6  Move stock           "Create Transfer Proposal" → POST /api/transfers
                        approve (Network/System Admin) → dispatch → receive
                        every step audited; receiving reconciles batches atomically

7  Buy what is missing   POST /api/procurement/analyze
                        only where no safe donor exists; approve → PO → receive

8  Explain              POST /api/assistant/chat
                        grounded answer + Decision Evidence panel
                        (Why • Affected Facilities • Recommended Action)

9  Stress-test          POST /api/simulation/run
                        +30 % demand, supplier delay, stock override — no writes
```

### 3.2 Page-by-page capability

| Page | What it does |
|---|---|
| **Central Dashboard** | 9 network KPIs, consumption trend, risk distribution, facility comparison, expiry monitoring, recent alerts/activity |
| **Stockout Predictions** | Per facility-medicine risk, DOS + uncertainty range, ROP, stockout date range, model name + MAE/RMSE, labelled supply-chain rules vs ML feature drivers |
| **Smart Redistribution** | OR-Tools proposals with donor/receiver stock before-after, distance, transit days, expiry validation, expected benefit |
| **Transfer Management** | Human-in-the-loop state machine: proposed → approved/rejected → dispatched → received |
| **Procurement Planning** | 14/30/60-day purchase quantities, urgency, required-by date, cost, approve/reject |
| **Batch & Expiry (FEFO)** | Batch registry + FEFO projections + **Recommended Action** badge and rationale |
| **What-If Simulation** | Demand surge / lead-time / stock scenarios with delta DOS and delta procurement |
| **AI Decision Assistant** | Grounded Q&A over verified JSON with deterministic fallback and evidence panel |
| **Facilities / Medicines / Inventory** | Full CRUD with facility scoping and audit trail |
| **Analytics & Reports** | Cross-network summary, accessible charts, CSV export |
| **Alerts & Audit** | Unresolved stockout alerts, resolve action, append-only audit log |
| **Users & Settings** | Role management (System Admin), demo reseed |

## Platform Walkthrough & Screenshots

| View | What It Demonstrates | Screenshot |
| :--- | :--- | :---: |
| **1. Role-Based Access & Login** | Split editorial showcase paired with `httpOnly` cookie authentication, rotating refresh tokens, and server-gated demo-role sign-in buttons (`Network Admin`, `System Admin`, `Facility A Manager`, `Procurement Officer`) — no passwords in the frontend. | <img src="docs/screenshots/01-login.webp" alt="ZeroOut role-based login screen" width="420" /> |
| **2. Command Dashboard & Network Pulse** | Live network KPIs (`12` facilities, `32` essential medicines, `356` monitored pairs), risk distribution donut, 30-day consumption ComposedChart, FEFO expiry watchlist, and facility inventory comparison. | <img src="docs/screenshots/02-dashboard.webp" alt="ZeroOut command dashboard" width="420" /> |
| **3. Demand & Stockout Forecast** | Chronological ML model selection (`Moving Average`, `Random Forest`, `Gradient Boosting`), DOS/ROP urgency bars, empirical demand uncertainty bands, and per-prediction ML feature drivers. | <img src="docs/screenshots/03-predictions.webp" alt="ZeroOut stockout predictions" width="420" /> |
| **4. Expiry Radar (FEFO)** | Batch-level First-Expiry-First-Out consumption projection, wastage-at-risk detection across Expired / Critical (`<=15d`) / Approaching (`16-45d`) / Safe windows, and quarantined disposal workflow. | <img src="docs/screenshots/04-expiry-fefo.webp" alt="ZeroOut FEFO expiry radar" width="420" /> |
| **5. Smart Redistribution (OR-Tools)** | Constrained MIP surplus-to-shortage matching enforcing donor safety buffers (`safety + 7d`), batch `expiry > transit + 7d`, and cold-chain storage compatibility, with deterministic FEFO fallback. | <img src="docs/screenshots/05-redistribution.webp" alt="ZeroOut smart redistribution engine" width="420" /> |
| **6. Order Planning & PO Chain** | Lead-time-aware procurement recommendations accounting for stock, expected demand, incoming POs, and planned transfers—atomically generating linked `PurchaseOrder` records on approval. | <img src="docs/screenshots/06-procurement.webp" alt="ZeroOut procurement planning" width="420" /> |
| **7. Supply Copilot (Grounded AI)** | Structured intent/entity routing backed by live facility-scoped database evidence (with optional Gemini narrative verification and automatic deterministic fallback explaining WHY, WHICH facilities, and WHICH action). | <img src="docs/screenshots/07-copilot.webp" alt="ZeroOut supply copilot assistant" width="420" /> |

## 4. Assumptions

1. **Simulated data.** All facilities, medicines, batches, consumption and suppliers are
   synthetic and seeded with `random.seed(42)`. No patient, prescription, or hospital
   operational data is present or required. See `backend/app/utils/seed.py`.
2. **Consumption is the demand proxy.** Historical `consumption_history` per
   facility-medicine is treated as demand. Returns, wastage during use, and stock
   transfers are not modelled as demand; they are modelled as inventory events.
3. **Lead time is a network average.** `Supplier.average_lead_time_days` is averaged over
   active suppliers to produce a single planning lead time, unless a simulation overrides it.
4. **One storage class per transfer.** A transfer is allowed only when donor batch and
   receiving facility declare an identical `storage_requirements` string. Cold-chain
   qualification is assumed to be captured there.
5. **Transport model.** Transit time is estimated as `0.25 + distance_km / 300` days
   (regional medical courier ≈ 300 km/day), with a minimum of 0.25 days.
6. **Currency and pricing.** `Medicine.unit_price` is a planning estimate in INR; it is
   used for cost projection only, not for accounting.
7. **SQLite for local development and tests; PostgreSQL in production.** Both paths use
   the same SQLAlchemy 2 models and Alembic migration.
8. **The AI assistant is optional.** Without `GEMINI_API_KEY` the deterministic grounded
   engine is used; every documented capability works in that mode.

---

## 5. Security & Defensive Architecture

| Control | Implementation |
|---|---|
| Password hashing | Argon2id (`argon2-cffi`) |
| Authentication | Typed JWT HS256 (`type`, `jti`, `exp`/`iat`) in **`httpOnly`, `SameSite=Lax`, `Secure`-in-production cookies** — 15-min access + rotating 7-day refresh (`POST /api/auth/refresh`), server-side `jti` revocation store (`refresh_tokens`/`revoked_tokens`, Alembic), real `POST /api/auth/logout` revoking active `jti`s (rotated/revoked reuse -> 401); Bearer accepted only as API/CLI fallback; **no JWT in web storage** |
| Password policy & lockout | Min **8 chars** on login/register/update, **12 chars** for System Administrator creation/bootstrap (identical backend Pydantic + frontend Zod); **5 consecutive failures -> 15-min account lockout (429)** on top of IP rate limiting (`REDIS_URL` fallback / `RATE_LIMIT_STORAGE_URI` configurable; production warns if still `memory://`) |
| Production seeding | Demo seed runs only outside production or with `ALLOW_DEMO_SEED=true`; in production the initial admin comes solely from `ADMIN_EMAIL`/`ADMIN_PASSWORD` (>= 12 chars, startup fails cleanly when unset with zero users); seeded accounts carry `must_change_password` |
| Authorization | 4-role RBAC **plus** object-level `verify_facility_access` on every facility-scoped route; facility-less managers fail closed (403); audit logs and network-wide redistribution analysis are System/Network Admin only; transfer dispatch/receive verify source/destination facility |
| Path traversal | SPA catch-all resolves and requires containment inside `frontend/dist` (`resolve_static_candidate`) |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, CSP; HSTS in production |
| Error disclosure | `/health` logs server-side and returns a constant 503 payload (CWE-209); prediction-worker `/status` exposes only a generic error string and scopes both `persisted_predictions` and `last_count` to the caller’s facility; FK/constraint violations map to a clean 422 |
| Secret custody | Gemini key sent as `x-goog-api-key` header, never in a query string |
| Abuse control | `slowapi`: login 15/min, refresh/logout 30/min, assistant 20/min, demo reset 3/min, predictions run 10/min, redistribution analyze 5/min, procurement analyze 10/min, simulation run 10/min |
| Transport | Explicit CORS allow-list, `TrustedHostMiddleware` in production; production startup **fails fast** on a default, placeholder, short, or low-entropy `SECRET_KEY`; `index.html` served `no-store`, hashed `/assets/*` immutable |
| Integrity | Atomic stock reconciliation with deterministic `Transfer → Inventory → MedicineBatch` `with_for_update()` row locks on transfer approve/reject/dispatch/receive and purchase-order receipt (plus procurement-recommendation transitions), immutable audit log, parameterised SQL only |

Full detail, including OWASP Top-10 mapping and the tests that prove each control:
[`SECURITY.md`](SECURITY.md).

## 6. Accessibility (WCAG 2.2 Level AA)

| Requirement | Implementation |
|---|---|
| Charts | All 7 figures wrapped in `AccessibleChart` → `role="img"` + descriptive `aria-label` + paired `.sr-only` data table; the visual SVG subtree is `aria-hidden="true"` |
| Landmarks | `<aside>`, `<nav>`, `<header>`, `<main id="main-content">` on authenticated pages and on the Login page |
| Skip link | `sr-only focus:not-sr-only` → `#main-content` (dashboard layout and Login page) |
| Dialogs | `role="dialog"`, `aria-modal`, `aria-labelledby`, `aria-describedby`, Escape, focus trap, focus restoration via the shared `useAccessibleDialog` hook (ConfirmDialog + Predictions compare modal; callback held in a ref so parent re-renders never re-steal focus); ConfirmDialog focuses Cancel first, disables both buttons while busy, and ignores Escape/backdrop dismissal while busy (`dismissible: !busy`); the mobile navigation drawer reuses the same hook — closed on mobile it is `inert` + `aria-hidden` + `max-lg:invisible`, open it traps Tab with the background `inert` and restores focus to the `aria-expanded`/`aria-controls` toggle on Escape |
| Async state | `LoadingSpinner` → `role="status" aria-live="polite"`; `SuccessBanner` → `role="status"`; `ErrorBanner` → `role="alert"` |
| Tables | `scope="col"` on all 70 column headers |
| Contrast | Body `#0f172a` 17.85:1, muted floor `slate-600` (`#475569`) 7.58:1, brand-800 obsidian `#18181b` 17.72:1 on white; light-surface focus rings **`brand-700` `#27272a` = 14.89:1** on white (>= 4.5:1, asserted by `contrast.test.ts`; up from brand-600 `#7a7a85` 4.24:1); input borders `slate-500` (`#64748b`) 4.76:1 on white; dark sidebar audited separately — `emerald-100` subtitle 17.54:1 on `brand-900`, weakest dark pairing (`slate-300` on `bg-white/10` nav hover over `brand-900`) 10.71:1, Sign Out `text-white` on `brand-700` hover 14.89:1, zero dark-on-dark pairings; zero `text-slate-400/500` in `frontend/src` |
| Keyboard | Mobile overlay is a `<button>`; all actions reachable by Tab with a global `:focus-visible` ring (`index.css`, brand-700 14.89:1 on white) plus `@media (prefers-reduced-motion: reduce)` handling plus explicit `focus-visible:ring-2` utilities on raw buttons — `emerald-300` rings (13.05:1 on `brand-900`, 11.62:1 on `brand-800`) inside dark sidebar containers |

Full audit and test mapping: [`ACCESSIBILITY.md`](ACCESSIBILITY.md).

## 7. Automated Test Results Scorecard

Measured in this repository at this commit.

| Suite | Tests | Passed | Failed | Coverage |
|---|---:|---:|---:|---|
| Backend — `cd backend && pytest -v --cov=app --cov-branch` | 319 | **317** (+2 PostgreSQL-gated skip locally; both pass against local PostgreSQL 16) | 0 | **97.90 %** statements (4,434 stmts covered / 4,529 valid, 95 missed; `coverage.xml` line-rate 0.9790) / **90.14 %** branches (`coverage.xml` branch-rate 0.9014, 1,024/1,136); combined 96 % |
| Frontend — `cd frontend && npm run test:coverage` | 127 | **127** | 0 | **98.65 %** statements / **90.70 %** branches / **78.6 %** funcs (zero stderr warnings) |
| Backend types — `mypy app` (strict: `disallow_untyped_defs`) | — | ✅ 0 errors (68 files) | 0 | — |
| Playwright E2E — `npx playwright test` | 4 | **4** | 0 | Chromium workflow with API-verified stock increases + real-browser axe (color-contrast enabled) on 6 routes (`/login`, `/`, `/predictions`, `/expiry`, `/redistribution`, `/assistant`) |
| PostgreSQL CI — `alembic upgrade head` + `alembic check` + PG suite | 2 | **2 passed** against local PostgreSQL 16 (Docker) with `TEST_DATABASE_URL`; CI job (`postgres:16-alpine`) runs the same suite | 0 | — |
| TypeScript — `npx tsc --noEmit` (strict + noUnusedLocals/Parameters) | — | ✅ 0 errors | 0 | — |
| Lint — `ruff check app tests` (E,F,I,B,S,UP,W incl. Bandit) · `npm run lint` (oxlint) | — | ✅ 0 errors, 0 warnings | 0 | — |
| Production build — `npm run build` | — | ✅ Vite phase 1.06 s (final measured run; 20 JS chunks, 300,189 bytes gzip via `gzip -c dist/assets/*.js | wc -c`) | 0 | — |
| **Total** | **446** | **444** locally (+2 PG-gated, passing with `TEST_DATABASE_URL`) | **0** | |

Backend coverage highlights (per-module combined cover): `app/algorithms/expiry.py`, `app/api/assistant.py`, `app/api/auth_helpers.py`, `app/api/dashboard.py`, `app/api/facilities.py`, `app/api/medicines.py`, `app/api/simulation.py`, `app/api/transfers.py`, `app/database/base.py`, `app/models/models.py`, `app/schemas/assistant.py`, `app/schemas/facilities.py`, `app/schemas/inventory.py`, `app/schemas/medicines.py`, `app/schemas/predictions.py`, `app/schemas/procurement.py`, `app/schemas/reports.py`, `app/schemas/simulation.py`, `app/schemas/transfers.py`, `app/services/assistant/context.py`, `app/services/assistant/entities.py`, `app/services/assistant_service.py`, `app/services/intelligence_service.py`, `app/services/prediction_job_types.py`, `app/utils/audit.py`, `app/utils/queries.py` at 100 %;
`app/algorithms/optimization.py` 95 %, `app/algorithms/procurement.py` 98 %, `app/algorithms/stockout.py` 99 %, `app/api/auth.py` 88 %, `app/api/batches.py` 98 %, `app/api/inventory.py` 97 %, `app/api/predictions.py` 99 %, `app/api/procurement.py` 90 %, `app/api/procurement_helpers.py` 96 %, `app/api/redistribution.py` 91 %, `app/api/reports.py` 98 %, `app/core/config.py` 94 %, `app/core/permissions.py` 90 %, `app/core/security.py` 96 %, `app/database/session.py` 91 %, `app/main.py` 96 %, `app/ml/forecasting.py` 93 %, `app/schemas/auth.py` 97 %, `app/schemas/redistribution.py` 97 %, `app/services/_common.py` 95 %, `app/services/assistant/engine.py` 98 %, `app/services/assistant/intent.py` 98 %, `app/services/expiry_service.py` 99 %, `app/services/prediction_worker.py` 98 %, `app/services/predictions_service.py` 97 %, `app/services/procurement_service.py` 87 %, `app/services/redistribution_service.py` 89 %, `app/services/simulation_service.py` 91 %, `app/services/transfer_service.py` 96 %, `app/utils/seed.py` 98 %, `app/utils/seed_catalog.py` 99 %.
Frontend highlights: `PredictionsPage.tsx` 99.03 % statements / 97.43 % branches and `AuthContext.tsx` 100 % statements / 100 % branches after targeted branch tests; lowest statement coverage is `api.ts` at 93.87 %. Full per-file table: [`TESTING.md`](TESTING.md).

Per-suite breakdown and the exact commands: [`TESTING.md`](TESTING.md).

## 8. Evaluation Focus Areas — Evidence Map

| Focus area | Evidence document | Prove-it code |
|---|---|---|
| Problem statement alignment | [`PROBLEM_ALIGNMENT.md`](PROBLEM_ALIGNMENT.md) | `backend/app/algorithms/*`, `backend/app/api/*` |
| Code quality | [`CODE_QUALITY.md`](CODE_QUALITY.md) | layered `api → services → algorithms`; strict TS |
| Security | [`SECURITY.md`](SECURITY.md) | `core/security.py`, `core/permissions.py`, `main.py` |
| Efficiency | [`EFFICIENCY.md`](EFFICIENCY.md) | `optimization.py` (5 s solver bound + edge guard), `expiry_service.py` version-keyed cache, forecast SHA-256 cache, `vite.config.ts` |
| Testing | [`TESTING.md`](TESTING.md) | `backend/tests/*`, `frontend/src/test/*`, `.github/workflows/ci.yml` |
| Accessibility | [`ACCESSIBILITY.md`](ACCESSIBILITY.md) | `components/UI.tsx`, `layouts/DashboardLayout.tsx` |
| Machine-readable summary | [`metadata.json`](metadata.json) | — |

## 9. Quickstart, Demo Credentials & Judge Walkthrough

### 9.1 Run locally

```bash
# --- Backend -------------------------------------------------------------
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"   # required: no hardcoded fallback
export ALLOW_DEMO_SEED=true   # local demo only (default in development)
alembic upgrade head
uvicorn app.main:app --reload --port 8000              # seeds demo data on first start (development only)

# --- Frontend (second terminal) -----------------------------------------
cd frontend
npm ci
npm run dev                                            # http://localhost:5173
```

The Vite dev server proxies `/api` and `/health` to `http://localhost:8000`.
API documentation is at `http://localhost:8000/docs`.

**Production deployment contract** (see the operator header in `Dockerfile` and
`render.yaml`): set `ENVIRONMENT=production`, a random `SECRET_KEY` (>= 32 chars),
`ADMIN_EMAIL` / `ADMIN_PASSWORD` (min 12 chars) to bootstrap the first admin, and
`TRUSTED_HOSTS` to the exact deployed hostname in Render hostname format
(e.g. `TRUSTED_HOSTS=zeroout.onrender.com` — comma-separated, no scheme, no
wildcards). Requests with an untrusted `Host` header are rejected with 400 by
`TrustedHostMiddleware`. Demo seeding stays off unless `ALLOW_DEMO_SEED=true`;
the shipped `render.yaml` is a **demo** Blueprint preset (`ALLOW_DEMO_SEED=true`,
free web + free PostgreSQL, generated `SECRET_KEY`) whose only prompted value is
`TRUSTED_HOSTS` — type the exact hostname shown in the Blueprint setup screen
and judges can log in with the demo accounts on first boot. For a locked-down
deploy set `ALLOW_DEMO_SEED=false` and add `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
The shipped `vercel.json` deploys the same app to Vercel at
https://zeroout-promptwars.vercel.app (Vite CDN + FastAPI Python Function +
Neon PostgreSQL, `TRUSTED_HOSTS=zeroout-promptwars.vercel.app`).

### 9.2 Demo credentials (simulated network)

**Local Development / Demo Seed Only (disabled in production)** — these accounts are created
only by the demo seed, which never runs when `ENVIRONMENT=production` unless
`ALLOW_DEMO_SEED=true`. No demo passwords are published anywhere: seeded demo
users get a password from the `DEMO_SEED_PASSWORD` environment variable, or a
strong random password generated per boot when it is unset. In the browser,
demo sign-in uses the server-gated `POST /api/auth/demo-login` role buttons
(shown only when the backend reports demo mode via `GET /api/auth/session`);
no password ever reaches the frontend. In production, set `ADMIN_EMAIL` /
`ADMIN_PASSWORD` (min 12 chars) instead; see [`SECURITY.md`](SECURITY.md).

| Role | Email | Demo sign-in |
|---|---|---|
| System Administrator | `sysadmin@zeroout.ai` | Demo-login role button (server-gated) |
| Network Administrator | `network@zeroout.ai` | Demo-login role button (server-gated) |
| Facility A Manager | `manager.a@zeroout.ai` | Demo-login role button (server-gated) |
| Procurement Officer | `procurement@zeroout.ai` | Demo-login role button (server-gated) |

### 9.3 Six-minute judge walkthrough

| Step | Where | What to look for |
|---|---|---|
| 1 | **Central Dashboard** | 12 facilities / 32 medicines KPIs, risk distribution, expiry monitoring (all charts have screen-reader twins) |
| 2 | **Stockout Predictions** | A row's *contributing factors* — the deterministic "why" |
| 3 | **Batch & Expiry (FEFO)** | The **Recommended Action** badge + rationale on each batch |
| 4 | **Smart Redistribution** | A proposal's donor→receiver stock transition, distance, transit days, expiry validation → *Create Transfer Proposal* |
| 5 | **Transfer Management** | Approve → dispatch → receive with audit entries |
| 6 | **Procurement Planning** | Quantity derived from demand + safety stock − stock − incoming − planned transfers |
| 7 | **AI Decision Assistant** | Ask *"Which medicines are at risk and why?"* → expand **Decision Evidence** |
| 8 | **What-If Simulation** | +30 % demand → delta days-of-stock and delta procurement |

## 10. Project Directory Structure

```text
ZeroOut/
├── backend/
│   ├── app/
│   │   ├── algorithms/          # pure decision logic (stockout, expiry, optimization, procurement)
│   │   ├── api/                 # 13 routers
│   │   ├── core/                # config, security primitives, RBAC
│   │   ├── database/            # engine, session, declarative base
│   │   ├── ml/forecasting.py    # model comparison + selection
│   │   ├── models/models.py     # 16 SQLAlchemy models
│   │   ├── schemas/               # Pydantic v2 domain modules (auth, facilities, inventory, predictions, assistant, ...)
│   │   ├── services/            # domain services + assistant/ package (intent, entities, context, engine) + facades
│   │   ├── utils/               # audit, query helpers, deterministic seed
│   │   └── main.py              # app assembly, security headers, SPA hosting
│   ├── alembic/                 # migration environment + initial + security/uncertainty schemas
│   ├── tests/                   # 319 collected pytest tests (317 passed + 2 PostgreSQL-gated; incl. auth-security, intent, uncertainty, hardening, Vercel, coverage-lift suites)
│   ├── requirements.txt
│   ├── pyproject.toml         # ruff configuration
│   └── pytest.ini
├── frontend/
│   ├── src/
│   │   ├── components/UI.tsx    # design system + AccessibleChart + ConfirmDialog
│   │   ├── ErrorBoundary.tsx    # render/lazy-chunk failure recovery (role=alert)
│   │   ├── contexts/            # auth context
│   │   ├── layouts/             # dashboard shell (landmarks, skip link)
│   │   ├── pages/               # 16 pages: 15 lazily-loaded + LoginPage (eager)
│   │   ├── services/api.ts      # axios instance + error normalisation
│   │   ├── hooks/               # useAccessibleDialog + useQueryResource (TanStack Query, AbortSignal)
│   │   ├── test/                # 127 vitest tests, 10 files (a11y + axe-core 16-page audit + contrast, pages, interactions, predictions/auth branch suites, app routes, dialogs; typed factories)
│   │   ├── App.tsx              # routes + code splitting
│   │   ├── index.css            # Tailwind layers, pure-white base
│   │   └── main.tsx
│   ├── tailwind.config.js       # brand green + teal accent tokens
│   ├── vite.config.ts           # manual chunks + coverage config
│   └── package.json
├── .github/workflows/ci.yml     # backend (ruff+mypy+coverage), postgres, frontend, Playwright e2e, repo-hygiene (< 10 MB)
├── e2e/workflow.spec.ts           # Playwright operator workflow (login -> ... -> inventory)
├── playwright.config.ts           # Playwright harness (backend + frontend webServers; binaries never committed)
├── .editorconfig
├── Dockerfile                   # multi-stage: node build → python runtime
├── .dockerignore                 # excludes .git/.venv/node_modules/*.db*/dist/coverage from the image
├── render.yaml                  # Render Blueprint TEMPLATE (web + postgres) — deployable template only; no live URL is claimed unless verified HTTP 200
├── build.sh
├── LICENSE                      # MIT
├── README.md
├── PROBLEM_ALIGNMENT.md
├── CODE_QUALITY.md
├── SECURITY.md
├── EFFICIENCY.md
├── TESTING.md
├── ACCESSIBILITY.md
└── metadata.json
```

---

### Disclaimer

ZeroOut is a decision-support demonstration built on simulated data. It is not a
medical device, does not provide clinical advice, and must not be used for patient care
decisions. All transfers and purchase orders require authorised human approval.
