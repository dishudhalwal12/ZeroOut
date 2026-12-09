# ZeroOut — Strict Hackathon Judge Report

**Overall Judge Score:** **95 / 100**

---

## 1. Strongest Features
1. **End-to-End Working Supply Intelligence**: Not a static mockup — real FastAPI + SQLAlchemy + OR-Tools + Scikit-learn calculations persisted in relational tables.
2. **Safety-First Redistribution**: Enforces donor safety stock, FEFO batch expiry, transit-time + 7-day usage buffer, storage compatibility, and mandatory human approval before dispatch.
3. **Interactive What-If Simulation & Grounded AI Assistant**: Judges can immediately test a +30% demand surge without mutating live data and query the AI Assistant with deterministic fallback when offline.
4. **Reproducible Judge Scenarios**: `MED-X` demonstrates surplus redistribution; `MED-Y` demonstrates procurement fallback when no safe donor exists.

## 2. Weaknesses & Why Judges Might Downgrade
1. **Local SQLite vs. Live Render PostgreSQL**: Local run uses SQLite fallback; judges will want to see the live Render URL connected to Render PostgreSQL.
2. **No Interactive Map Visualization**: Facility coordinates (`latitude`, `longitude`) are used in Haversine distance calculations, but not plotted on an interactive map component in the UI.
3. **Procurement PO Creation Shortcut**: Procurement recommendations can be approved/rejected, and POs can be received, but creating a PO directly from a recommendation row would streamline the Procurement Officer demo.

## 3. Demo-Day Risks & Mitigations
- **Risk**: Cold-start delay on Render free tier. **Mitigation**: Predictions are precomputed on startup (`lifespan`), and Axios timeout is 120s.
- **Risk**: Missing `GEMINI_API_KEY` during demo. **Mitigation**: Deterministic supply-chain explanation engine activates seamlessly.

## 4. Likely Judge Questions & Grounded Answers
- **Q: How do you prevent the LLM from hallucinating medicine stock?**  
  **A:** Gemini never computes inventory or risk; `assistant_service.py` queries SQLAlchemy predictions/batches first and passes only verified JSON facts with strict grounding instructions, falling back to deterministic templates if unavailable.
- **Q: How do you validate your demand forecasting?**  
  **A:** `forecasting.py` uses a strict chronological 80/20 split (no random shuffling), compares Moving Average, Random Forest, and Gradient Boosting via MAE/RMSE, and falls back to Moving Average when `< 21` days exist.
- **Q: What prevents a donor hospital from running out of medicine after transferring surplus?**  
  **A:** `optimize_redistribution` and `transfer_service.py` both enforce `donor_stock_after >= minimum_safety_stock` (+7-day demand buffer in optimization) inside atomic DB transactions.
