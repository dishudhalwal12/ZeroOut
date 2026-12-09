# ZeroOut – Predictive Healthcare Medicine Supply Intelligence Network

**Predict Medicine Shortages. Prevent Waste. Connect Healthcare Facilities.**

---

## 1. Project Title
**ZeroOut** — Predictive Healthcare Medicine Supply Intelligence Network

## 2. Problem Statement
Healthcare facilities frequently experience sudden stockouts of essential and life-saving medicines while neighboring facilities hold unused surplus or stock approaching expiry. Without centralized visibility, predictive forecasting, and constrained optimization, facilities react too late—leading to emergency procurement delays, medicine wastage, and preventable supply disruptions.

## 3. Proposed Solution
ZeroOut is an end-to-end, AI-powered healthcare supply-chain decision-support platform that:
1. Monitors facility-level and batch-level inventory across a connected healthcare network.
2. Predicts future medicine stockouts using time-series machine learning and deterministic supply-chain formulas.
3. Tracks batch expiry using **FEFO (First Expiry, First Out)** to detect wastage risk early.
4. Matches shortage facilities with safe donor surplus using **Google OR-Tools** constrained optimization, enforcing safety stock, expiry validity, storage compatibility, and human-in-the-loop approval.
5. Calculates optimal procurement quantities when no safe donor exists.
6. Provides an **Interactive What-If Simulation** engine and a grounded **AI Decision Assistant**.

## 4. Chosen Challenge Vertical
Healthcare Supply-Chain Intelligence & Predictive Resource Optimization.

## 5. Main Features
- **Central Command Dashboard**: Real-time KPIs, risk distribution, consumption trends, facility comparisons, expiry monitoring, alerts, and audit activity.
- **Predictive Stockout Intelligence**: Days of Stock (DOS), Reorder Point (ROP), projected stockout dates, risk classification, and ML demand forecasting.
- **Medicine Expiry Intelligence (FEFO)**: Batch-level tracking, expiry categories, expected consumption before expiry, and quantity-at-risk calculations.
- **Smart Resource Redistribution Engine**: Multi-donor, multi-receiver OR-Tools optimization with safety stock, expiry, storage, and distance constraints.
- **Transfer Management**: Human-in-the-loop proposal, approval, dispatch, and atomic inventory receipt workflow.
- **Intelligent Procurement Planning**: 14/30/60-day purchase recommendations accounting for incoming POs and planned transfers, with duplicate prevention.
- **Interactive What-If Simulation**: Non-destructive scenario modeling (e.g., +30% demand surge, supplier delays, stock overrides).
- **AI Decision Assistant**: Grounded Q&A using optional Gemini API with automatic deterministic template fallback.
- **Operations & Administration**: Facility, medicine, inventory, batch, user, alert, and audit log management + CSV export.

## 6. System Architecture
```
React + TypeScript + Tailwind + Recharts (SPA)
        │  HTTPS / REST JSON (JWT Bearer)
        ▼
FastAPI Backend (Routers -> Services -> Algorithms / ML / OR-Tools)
        │  SQLAlchemy 2.x + Alembic Migrations
        ▼
PostgreSQL (Render Production) / SQLite (Local Dev Fallback)
```
In production on Render, a single Web Service runs FastAPI + Uvicorn and serves the built React static bundle (`frontend/dist`) with SPA client-side routing fallback.

## 7. Technology Stack
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, React Router, Axios, React Hook Form, Zod, Lucide Icons
- **Backend**: Python, FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic, Uvicorn, SlowAPI
- **Database**: PostgreSQL (`psycopg` v3), SQLite fallback for local development/testing
- **Machine Learning**: Pandas, NumPy, Scikit-learn (Moving Average baseline, Random Forest Regressor, Gradient Boosting Regressor)
- **Optimization**: Google OR-Tools (`pywraplp` CBC MIP solver)

## 8. Database Architecture
Relational tables managed via Alembic (`backend/alembic/versions/`):
- `users`, `facilities`, `medicines`, `inventory` (unique `(facility_id, medicine_id)`), `medicine_batches`, `consumption_history`, `suppliers`, `purchase_orders`, `transfers`, `predictions`, `recommendations`, `alerts`, `audit_logs`.

## 9. Machine Learning Methodology
- **Models Compared**:
  1. 7-Day Moving Average (transparent baseline)
  2. Random Forest Regressor (`n_estimators=40, max_depth=6`)
  3. Gradient Boosting Regressor (`n_estimators=40, max_depth=3`)
- **Features**: `lag_1`, `lag_3`, `lag_7`, `roll_7`, `roll_14`, `trend_idx`.
- **Validation**: Strict chronological 80/20 time-based train/test split (no random shuffling). Evaluated using **MAE** and **RMSE**; the model with lowest validation RMSE is selected.
- **Insufficient Data Guard**: If `< 21` daily observations exist, the system falls back to the Moving Average baseline and explicitly flags insufficient training data.

## 10. Stockout Calculation Methodology
- **Days of Stock (DOS)**: $\text{DOS} = \frac{\text{Available Usable Stock}}{\text{Average Daily Demand}}$
- **Reorder Point (ROP)**: $\text{ROP} = (\text{Average Daily Demand} \times \text{Lead Time}) + \text{Safety Stock}$
- **Risk Classification Rules**:
  - **Critical**: Usable stock = 0, or $\text{DOS} \le 3$ (+1d for Critical medicines), or $\text{DOS} < 0.5 \times \text{Lead Time}$.
  - **High**: $\text{DOS} \le \text{Lead Time}$ (+1d for Critical medicines), or $\text{Usable Stock} \le \text{Safety Stock}$.
  - **Medium**: $\text{DOS} \le \text{Lead Time} + 7$, or $\text{Usable Stock} \le \text{ROP}$.
  - **Low**: Healthy coverage above ROP and $\text{Lead Time} + 7$ days.

## 11. Expiry Intelligence Methodology
- **Categories**: `Expired` ($\le 0$ days), `Critical` ($1\text{–}15$ days), `Approaching Expiry` ($16\text{–}45$ days), `Safe` ($> 45$ days).
- **FEFO Allocation**: Batches are sorted by `expiry_date ASC`. Expected consumption before expiry is simulated sequentially to compute `quantity_at_risk`. Expired batches are never recommended for transfer.

## 12. Redistribution Optimization Methodology
Google OR-Tools CBC solver minimizes:
$$\sum_{r} w_{\text{unmet}} \cdot \text{unmet}_r + \sum_{d,r} w_{\text{transport}} \cdot \text{dist}_{d,r} \cdot x_{d,r} - \sum_{d,r} w_{\text{expiry}} \cdot \text{expiry\_urgency}_d \cdot x_{d,r}$$
Subject to:
- Donor never drops below `minimum_safety_stock` (+7d demand buffer).
- Transfer quantity $\le$ batch quantity.
- Batch expiry $>$ transit time + 7-day usage buffer.
- Storage requirements match.
- Human approval required before dispatch.

## 13. Procurement Methodology
$$\text{Purchase Qty} = \max\left(0,\; \text{Expected Demand}_{\text{horizon}} + \text{Safety Stock} - \text{Usable Stock} - \text{Incoming POs} - \text{Planned Transfers}\right)$$
Duplicate pending procurement recommendations per `(facility_id, medicine_id)` are prevented.

## 14. AI Assistant Methodology
Retrieves live database predictions, expiring batches, redistribution proposals, and procurement plans. Uses Gemini API (`GEMINI_API_KEY`) when configured with strict grounding instructions (never invents inventory or clinical advice), and automatically falls back to deterministic explainable templates when offline or unconfigured.

## 15. Installation Instructions
```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Frontend (in another terminal)
cd frontend
npm install
npm run dev
```

## 16. Environment Variables
See `.env.example` for all supported variables (`SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `GEMINI_API_KEY`, `GEMINI_MODEL`).

## 17. Database Migration Instructions
```bash
cd backend
alembic upgrade head
```

## 18. Demo Credentials (Simulated Data)
| Role | Email | Password |
|---|---|---|
| Network Administrator | `network@zeroout.ai` | `Network@1234` |
| System Administrator | `sysadmin@zeroout.ai` | `Admin@1234` |
| Facility A Manager | `manager.a@zeroout.ai` | `Facility@1234` |
| Procurement Officer | `procurement@zeroout.ai` | `Procure@1234` |

**Judge Scenarios**:
- **Scenario 1 (Redistribution)**: Select **Medicine X** (`MED-X`) — Facility A has 5 units (2/day, Critical), Facility B has 100 units (surplus). Run Stockout Analysis -> Optimize Redistribution -> Create & Approve Transfer -> Verify atomic inventory update.
- **Scenario 2 (Procurement)**: Select **Medicine Y** (`MED-Y`) — Facility A has 4 units (3/day, Critical), no facility has safe surplus -> Procurement Planning recommends purchase order.

## 19. Testing Instructions
```bash
# Backend Pytest suite
cd backend
python -m pytest -v

# Frontend Vitest suite
cd frontend
npm test
```

## 20. Deployment Instructions (Render)
1. Push this repository (single `main` branch) to GitHub.
2. On Render, create a **Blueprint** using `render.yaml` (provisions 1 Web Service + 1 PostgreSQL database).
3. Optionally set `GEMINI_API_KEY` in the Render Web Service environment variables.
4. Render builds the React frontend (`npm run build`), runs `alembic upgrade head`, and starts `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
5. Verify `/health` returns `{"status": "healthy", "database": "connected"}`.

## 21. Assumptions and Limitations
- All facilities, medicines, batches, and consumption histories are **simulated** (`seed=42`) and contain no real patient or hospital data.
- Local development defaults to SQLite when `DATABASE_URL` is not set to PostgreSQL; production uses Render PostgreSQL.
- No real hospital ERP integration or physical logistics dispatch is performed.

## 22. Security Considerations
- Argon2 password hashing (`argon2-cffi`), JWT authentication (`PyJWT`), RBAC role enforcement, facility-scoped access checks, SlowAPI rate limiting on login, Pydantic input validation, parameterized SQLAlchemy queries, atomic transfer transactions, and immutable audit logs.

## 23. Future Improvements
- Live HL7/FHIR or ERP webhook ingestion for real-time consumption feeds.
- Multi-echelon cold-chain IoT temperature telemetry alerts.
- Automated supplier EDI purchase order integration.
