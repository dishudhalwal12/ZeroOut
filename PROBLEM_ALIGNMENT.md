# Problem Alignment — Requirements Traceability Matrix

**Challenge:** *The Last-Mile Healthcare Crisis: Preventing Essential Medicine Stockouts Before They Happen*

Every row below maps a verbatim requirement from the problem statement to the exact
ZeroOut implementation and the test that proves it. Nothing in this document is
aspirational: every path exists in this repository and every test passes in CI.

---

## 1. Core Feature Traceability

| # | Requirement (verbatim from the brief) | Backend implementation | API surface | Frontend surface | Proof (test) |
|---|---|---|---|---|---|
| 1 | **Predictive Stockout Intelligence** — "analyses historical medicine consumption and current inventory to predict which medicines are likely to run out and when" | `backend/app/ml/forecasting.py` (7-day moving average baseline vs Random Forest vs Gradient Boosting, chronological 80/20 holdout, lowest-RMSE selection) + `backend/app/algorithms/stockout.py` (`calculate_days_of_stock`, `calculate_reorder_point`, `classify_stockout_risk`, `project_stockout_date`) + `backend/app/services/intelligence_service.py::run_predictions` | `POST /api/predictions/run`, `GET /api/predictions`, `GET /api/predictions/{id}`, `GET /api/predictions/{id}/compare` | `frontend/src/pages/PredictionsPage.tsx` | `tests/test_api_features.py::test_prediction_run_returns_ml_and_risk_fields`, `tests/test_algorithm_edge_cases.py` (13 stockout tests) |
| 2 | **Medicine Expiry Intelligence** — "identify medicines approaching expiry and recommend inventory actions to minimise avoidable wastage" | `backend/app/algorithms/expiry.py` — FEFO cumulative-consumption projection (`analyze_fefo_batches`) **plus deterministic `recommend_expiry_action`** returning `DISPOSE_EXPIRED`, `URGENT_REDISTRIBUTE`, `PRIORITIZE_FEFO_DISPENSE`, `REDUCE_REORDER_AND_MONITOR`, `SAFE_HOLD` with a human-readable `action_rationale` | `GET /api/expiry/overview`, `GET /api/expiry/at-risk`, `GET/POST/PUT/DELETE /api/batches` | `frontend/src/pages/ExpiryPage.tsx` (dedicated **Recommended Action** column with badge + rationale) | `tests/test_algorithm_edge_cases.py` (9 expiry/action tests), `tests/test_security_controls.py::test_expiry_at_risk_exposes_recommended_action`, `tests/test_patch_regressions.py::test_expiry_cache_invalidated_by_po_receive_and_prediction_run`, `frontend/src/test/a11y.test.tsx::ExpiryPage renders Recommended Action badges…` |
| 3 | **Smart Resource Redistribution** — "identify facilities with surplus stock and match them with facilities facing predicted shortages, considering expiry dates and transportation constraints" | `backend/app/algorithms/optimization.py` — Google OR-Tools CBC mixed-integer program (eligible surplus, batch capacity, receiver demand balance, storage compatibility, expiry-validity-vs-transit, haversine distance, expiry-urgency objective) + deterministic FEFO-then-distance fallback when the solver is unavailable **or returns INFEASIBLE/non-optimal** | `POST /api/redistribution/analyze`, `GET /api/redistribution/recommendations` | `frontend/src/pages/RedistributionPage.tsx` (proposal cards + "Create Transfer Proposal") | `tests/test_api_features.py::test_redistribution_analysis_generates_proposals`, `tests/test_algorithm_edge_cases.py` (10 optimization tests incl. INFEASIBLE fallback) |
| 4 | **Intelligent Procurement Planning** — "generate purchase recommendations based on consumption trends, available stock, expected demand and replenishment lead times" | `backend/app/algorithms/procurement.py::calculate_procurement` — expected demand × planning period + safety stock − usable stock − confirmed/approved incoming POs (never unapproved `pending`) − planned redistributions, with urgency tiers and `required_by_date = stockout_date − lead_time` | `POST /api/procurement/analyze`, `GET /api/procurement/recommendations`, `POST .../approve`, `POST .../reject`, `POST /api/purchase-orders`, `POST /api/purchase-orders/{id}/receive` | `frontend/src/pages/ProcurementPage.tsx` | `tests/test_api_features.py::test_procurement_analysis_and_approval`, `tests/test_algorithm_edge_cases.py` (5 procurement tests) |
| 5 | **AI Decision Intelligence** — "explain why a shortage may occur, which facilities are affected and which supply-chain action could reduce the risk" | `backend/app/services/assistant_service.py` — `supply_chain_action()` maps risk tier → concrete action; `_gather_context()` attaches `contributing_factors` (the stored root cause), `affected_facilities`, and per-batch `recommended_action`. Grounded Gemini call (header-based key) with a fully deterministic fallback that always renders **Why / Affected facilities / Recommended action** | `POST /api/assistant/chat` | `frontend/src/pages/AssistantPage.tsx` — collapsible **"Decision Evidence (Why • Affected Facilities • Recommended Action)"** panel rendered from `supporting_data` | `tests/test_assistant_and_crud.py` (6 assistant-branch tests), `tests/test_security_controls.py::test_assistant_returns_grounded_decision_evidence`, `tests/test_patch_regressions.py::test_gemini_mocked_success_via_header_key`, `::test_gemini_http_failure_falls_back_deterministically`, `::test_assistant_evidence_is_facility_scoped_and_named`, `frontend/src/test/a11y.test.tsx::AssistantPage renders the grounded Decision Evidence panel` |

## 2. Realistic Example (Medicine X / Y / Z) Traceability

The brief's worked example is reproduced by the deterministic seed and exercised end to end.

| Brief scenario | ZeroOut implementation | Verification |
|---|---|---|
| "Facility A may run out of Medicine X in four days" | `stockout.py::project_stockout_date` walks the daily balance forward (crediting same-day deliveries first) and returns the first date it reaches zero | `test_evaluation_stockout_reports_contributing_factors`, `test_projection_counts_incoming_orders`, `test_patch_regressions.py::test_day0_incoming_po_is_credited_in_projection` |
| "Facility B has sufficient Medicine X stock" | `intelligence_service.py::analyze_redistribution` classifies a facility as a **donor** only when `usable − (safety_stock + 7 × daily_demand) > 0` | `test_redistribution_analysis_generates_proposals` |
| "Some of Facility B's stock may expire before being consumed" | `expiry.py::analyze_fefo_batches` simulates consumption in FEFO order and computes `quantity_at_risk` | `test_fefo_batches_carry_recommended_action` |
| "The platform recommends a possible redistribution, checks stock constraints and generates a transfer proposal for authorised personnel" | `optimization.py::optimize_redistribution` → `Recommendation` rows → `POST /api/transfers` → approve → dispatch → receive, each step audited and stock-reconciled | `test_inventory_batch_reconciliation_and_transfer_guards`, `test_cross_facility_transfer_is_forbidden` |
| "No physical intervention is expected… demonstrate the intelligence and decision-making workflow using simulated data" | `backend/app/utils/seed.py` (12 facilities, 32 medicines, 356 inventory pairs, 460 batches, 180-day consumption history for primary pairs / 45-day for others, 6 suppliers, 4 role accounts) + `POST /api/admin/reset-demo` | `test_admin_reset_requires_system_admin` |

## 3. Requirement Coverage Summary

| Requirement class | Covered | Evidence |
|---|---|---|
| 5/5 core features | ✅ | Section 1 |
| Batch/expiry-level inventory (not just aggregate) | ✅ | `models.MedicineBatch`, `expiry.py`, `/api/batches` |
| Transportation constraints in redistribution | ✅ | `optimization.py` haversine + `estimate_transport_days` + expiry-vs-transit filter |
| Human-in-the-loop approvals | ✅ | `transfer_service.py` (propose → approve → dispatch → receive), procurement approve/reject |
| Explainability of every recommendation | ✅ | `contributing_factors`, `action_rationale`, `expected_benefit`, `explanation`, Decision Evidence panel |
| Simulated data only, no PHI | ✅ | `seed.py` deterministic `random.seed(42)`, README disclaimer, `is_simulated_data: true` in reports |
