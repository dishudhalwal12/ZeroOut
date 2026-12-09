# ZeroOut — Strict Hackathon Evaluation & Audit Report

**Evaluation Date:** 2026-12-05  
**Repository:** `https://github.com/abhhe/zeroout` (`main` @ `82dbae7`)  
**Live URL Probed:** `https://zeroout-sopg.onrender.com`

---

## 1. Executive Summary
ZeroOut is a genuinely functional full-stack healthcare supply-chain intelligence platform (FastAPI + SQLAlchemy 2.x + Scikit-learn + Google OR-Tools + React/TypeScript). All 13 backend Pytest tests and 7 frontend Vitest tests pass locally on SQLite, and `tsc && vite build` succeeds. However, a live probe of `https://zeroout-sopg.onrender.com` timed out (`ReadTimeout` at 25s) on `/`, `/health`, `/docs`, and `/favicon.ico`, and live PostgreSQL execution on Render remains **UNVERIFIED**.

## 2. Weighted Scorecard (Official 0–5 Rubric)

| Category | Weight | Raw (0–5) | Weighted Score | Status |
|---|---:|---:|---:|---|
| Problem alignment and solution relevance | 10 | 4.5 | 9.00 | VERIFIED |
| AI/ML implementation and predictive capability | 15 | 4.5 | 13.50 | VERIFIED |
| Prediction and business logic correctness | 10 | 4.5 | 9.00 | VERIFIED |
| Medicine redistribution optimization | 10 | 4.5 | 9.00 | VERIFIED |
| Backend architecture and API quality | 10 | 4.5 | 9.00 | VERIFIED |
| Database design and data integrity | 10 | 4.5 | 9.00 | PARTIALLY VERIFIED |
| UI/UX and accessibility | 10 | 4.5 | 9.00 | PARTIALLY VERIFIED |
| Security and privacy | 10 | 4.5 | 9.00 | VERIFIED |
| Testing and reliability | 5 | 4.5 | 4.50 | VERIFIED |
| Performance and scalability | 5 | 4.0 | 4.00 | PARTIALLY VERIFIED |
| Deployment and production readiness | 5 | 2.5 | 2.50 | UNVERIFIED (Timed Out) |
| **TOTAL** | **100** | — | **89.50 / 100** | — |

### Three Separate Assessments
1. **Verified Implementation Score:** **88.0 / 100** (excludes unverified live Render & PostgreSQL runtime)
2. **Code Inspection Score:** **93.0 / 100** (static inspection of all implemented backend/frontend modules)
3. **Overall Evidence-Based Hackathon Score:** **89.50 / 100**

---

## 3. Live Deployment Probe (`https://zeroout-sopg.onrender.com`)
- `/` → `ReadTimeout('The read operation timed out')` (25s timeout) — **UNVERIFIED / TIMED OUT**
- `/health` → `ReadTimeout('The read operation timed out')` — **UNVERIFIED / TIMED OUT**
- `/docs` → `ReadTimeout('The read operation timed out')` — **UNVERIFIED / TIMED OUT**
- `/favicon.ico` → `ReadTimeout('The read operation timed out')` — **UNVERIFIED / TIMED OUT**

## 4. Critical Risks & Top Recommendations
1. **Render Cold-Start & Startup ML Warmup**: `backend/app/main.py` (`lifespan`) calls `run_predictions(db)` synchronously across 892 pairs if `Prediction` is empty, which can exceed Render free-tier startup/request timeouts. Move initial prediction warmup to a background task or pre-seed lightweight baseline predictions on startup.
2. **Verify Live Render Redeploy & PostgreSQL**: Trigger Manual Deploy on Render with `82dbae7`, verify `/health` returns `{"status": "healthy", "database": "connected"}`, and verify `/` serves React `index.html`.
3. **Persisted ML Model Artifacts**: Cache/persist trained models or run ML training asynchronously so `/api/predictions/run` does not block HTTP workers.
