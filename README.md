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
| **Tests** | **255 automated tests passing** (178 backend pytest · 77 frontend vitest) |
| **Coverage** | **98.32 %** backend statements (2,918 stmts, 49 missed) / **91.78 %** backend branches · **99.02 %** frontend statements (89.77 % branches, 80.51 % funcs) |
| **Repo size** | **< 2.2 MB including `.git`** · single branch `main` on `origin` |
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
                                               │ HTTPS · JSON · JWT Bearer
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
│  │ intelligence_service  → predictions, expiry, redistribution,      │   │
│  │                          procurement, simulation, TTL cache       │   │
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
        │  13 tables: users · facilities · medicines ·         │
        │  inventory · medicine_batches · consumption_history ·│
        │  suppliers · purchase_orders · transfers ·           │
        │  predictions · recommendations · alerts · audit_logs │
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

## 2. Approach and Logic

### 2.1 Design principles

1. **Deterministic core, AI on the edges.** Every number the system commits to —
   days of stock, reorder point, transfer quantity, purchase quantity, expiry action —
   is produced by pure, testable algorithms. The optional LLM only *narrates* those numbers,
   and its output is context-grounded with structured database evidence plus a post-generation
   numeric grounding check that falls back to the deterministic template when ungrounded.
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
says so in `confidence_note`.

## 3. How the Solution Works

### 3.1 End-to-end workflow

```
1  Seed / ingest        12 facilities, 32 medicines, batch inventory, 180-day history for primary pairs (45-day for others)
                        └─ utils/seed.py (deterministic, idempotent)

2  Predict              POST /api/predictions/run
                        forecasting → demand; stockout → DOS, ROP, risk, date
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
| **Stockout Predictions** | Per facility-medicine risk, DOS, ROP, stockout date, model name + MAE/RMSE, contributing factors |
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

## 4. Assumptions Made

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
| Authentication | JWT HS256 with `exp`/`iat`, validated on every request |
| Authorization | 4-role RBAC **plus** object-level `verify_facility_access` on every facility-scoped route; facility-less managers fail closed (403); audit logs and network-wide redistribution analysis are System/Network Admin only; transfer dispatch/receive verify source/destination facility |
| Path traversal | SPA catch-all resolves and requires containment inside `frontend/dist` (`resolve_static_candidate`) |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, CSP; HSTS in production |
| Error disclosure | `/health` logs server-side and returns a constant 503 payload (CWE-209); prediction-worker `/status` exposes only a generic error string and scopes both `persisted_predictions` and `last_count` to the caller’s facility; FK/constraint violations map to a clean 422 |
| Secret custody | Gemini key sent as `x-goog-api-key` header, never in a query string |
| Abuse control | `slowapi`: login 15/min, assistant 20/min, demo reset 3/min, predictions run 10/min, redistribution analyze 5/min, procurement analyze 10/min |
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
| Tables | `scope="col"` on all 68 column headers |
| Contrast | Body `#0f172a` 17.85:1, muted floor `slate-600` (`#475569`) 7.58:1, brand green `#065f46` 7.68:1 on white; input borders `slate-500` (`#64748b`) 4.76:1 on white; dark sidebar audited separately — `emerald-100` subtitle 8.57:1 on `brand-900`, weakest dark pairing (`slate-300` on `brand-800` hover) 5.18:1, Sign Out `text-white` on `brand-700` hover 5.48:1, zero dark-on-dark pairings; zero `text-slate-400/500` in `frontend/src` |
| Keyboard | Mobile overlay is a `<button>`; all actions reachable by Tab with a global `:focus-visible` ring (`index.css`, brand-600 3.77:1 on white) plus explicit `focus-visible:ring-2` utilities on raw buttons — `emerald-300` rings (6.38:1 on `brand-900`, 5.04:1 on `brand-800`) inside dark sidebar containers |

Full audit and test mapping: [`ACCESSIBILITY.md`](ACCESSIBILITY.md).

## 7. Automated Test Results Scorecard

Measured in this repository at this commit.

| Suite | Tests | Passed | Failed | Coverage |
|---|---:|---:|---:|---|
| Backend — `cd backend && pytest -v --cov=app --cov-branch` | 178 | **178** | 0 | **98.32 %** statements (2,918 stmts, 49 missed) / **91.78 %** branches (706 branches, 58 partial); combined 97.05 % |
| Frontend — `cd frontend && npm run test:coverage` | 77 | **77** | 0 | **99.02 %** statements / **89.77 %** branches / **80.51 %** funcs (zero stderr warnings) |
| TypeScript — `npx tsc --noEmit` (strict + noUnusedLocals/Parameters) | — | ✅ 0 errors | 0 | — |
| Lint — `ruff check app tests` · `npm run lint` (oxlint) | — | ✅ 0 errors, 0 warnings | 0 | — |
| Production build — `npm run build` | — | ✅ Vite phase 1.06 s; full `tsc && vite build` wall 1.98 s (final measured run; 19 JS chunks, 280.42 kB gzip by Vite’s per-chunk figures) | 0 | — |
| **Total** | **255** | **255** | **0** | |

Backend coverage highlights (per-module combined cover): `algorithms/expiry.py`, `algorithms/procurement.py`, `algorithms/stockout.py`, `api/assistant.py`, `api/dashboard.py`, `api/facilities.py`, `api/medicines.py`, `api/reports.py`, `api/simulation.py`, `api/transfers.py`, `core/config.py`, `core/permissions.py`, `core/security.py`, `database/base.py`, `models/models.py`, `schemas/schemas.py`, `utils/audit.py`, `utils/queries.py` at 100 %;
`api/auth.py` 99 %, `api/batches.py` 98 %, `api/predictions.py` 98 %, `api/procurement.py` 99 %, `services/assistant_service.py` 97 %, `services/intelligence_service.py` 96 %, `utils/seed.py` 99 %.
Frontend highlights: `App.tsx` 100 %, `ErrorBoundary.tsx` 100 %, `DashboardPage.tsx` 100 %, `ExpiryPage.tsx` 100 %, `ReportsPage.tsx` 100 %, `SimulationPage.tsx` 100 %, `AssistantPage.tsx` 100 %, `SettingsPage.tsx` 100 %, `RedistributionPage.tsx` 100 %, `api.ts` 96.96 %;
lowest page is `AlertsPage.tsx` at 97.02 % statements. Full per-file table: [`TESTING.md`](TESTING.md).

Per-suite breakdown and the exact commands: [`TESTING.md`](TESTING.md).

## 8. Evaluation Focus Areas — Evidence Map

| Focus area | Evidence document | Prove-it code |
|---|---|---|
| Problem statement alignment | [`PROBLEM_ALIGNMENT.md`](PROBLEM_ALIGNMENT.md) | `backend/app/algorithms/*`, `backend/app/api/*` |
| Code quality | [`CODE_QUALITY.md`](CODE_QUALITY.md) | layered `api → services → algorithms`; strict TS |
| Security | [`SECURITY.md`](SECURITY.md) | `core/security.py`, `core/permissions.py`, `main.py` |
| Efficiency | [`EFFICIENCY.md`](EFFICIENCY.md) | `optimization.py`, `intelligence_service.py` cache, `vite.config.ts` |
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
alembic upgrade head
uvicorn app.main:app --reload --port 8000              # seeds demo data on first start

# --- Frontend (second terminal) -----------------------------------------
cd frontend
npm ci
npm run dev                                            # http://localhost:5173
```

The Vite dev server proxies `/api` and `/health` to `http://localhost:8000`.
API documentation is at `http://localhost:8000/docs`.

### 9.2 Demo credentials (simulated network)

| Role | Email | Password |
|---|---|---|
| System Administrator | `sysadmin@zeroout.ai` | `Admin@1234` |
| Network Administrator | `network@zeroout.ai` | `Network@1234` |
| Facility A Manager | `manager.a@zeroout.ai` | `Facility@1234` |
| Procurement Officer | `procurement@zeroout.ai` | `Procure@1234` |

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
│   │   ├── models/models.py     # 13 SQLAlchemy models
│   │   ├── schemas/schemas.py   # Pydantic v2 contracts
│   │   ├── services/            # orchestration (intelligence, assistant, transfer, worker)
│   │   ├── utils/               # audit, query helpers, deterministic seed
│   │   └── main.py              # app assembly, security headers, SPA hosting
│   ├── alembic/                 # migration environment + initial schema
│   ├── tests/                   # 178 pytest tests (algorithms, API, security, worker, patch/surgical/coverage-lift regressions)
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
│   │   ├── hooks/               # useAccessibleDialog (shared dialog focus/Escape/trap/restore)
│   │   ├── test/                # 77 vitest tests, 7 files (a11y, pages, interactions, app routes, redistribution/expiry/dialogs, coverage-lift)
│   │   ├── App.tsx              # routes + code splitting
│   │   ├── index.css            # Tailwind layers, pure-white base
│   │   └── main.tsx
│   ├── tailwind.config.js       # brand green + teal accent tokens
│   ├── vite.config.ts           # manual chunks + coverage config
│   └── package.json
├── .github/workflows/ci.yml     # backend + frontend + coverage + build
├── .editorconfig
├── Dockerfile                   # multi-stage: node build → python runtime
├── .dockerignore                 # excludes .git/.venv/node_modules/*.db*/dist/coverage from the image
├── render.yaml                  # Render blueprint (web + postgres)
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
