import re
from datetime import date
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.core.config import get_settings
from app.models import Facility, Inventory, Medicine, Prediction, PurchaseOrder, Recommendation
from app.services.intelligence_service import (
    get_average_lead_time,
    get_expiry_overview,
    get_usable_stock,
    run_predictions,
)
from app.utils.queries import get_facility_and_medicine_maps


def supply_chain_action(risk_level: str) -> str:
    """Deterministic supply-chain action that reduces risk for a shortage."""
    if risk_level == "Critical":
        return (
            "Trigger emergency redistribution from the nearest surplus facility; if no donor "
            "passes the expiry and transport checks, approve expedited procurement immediately."
        )
    if risk_level == "High":
        return (
            "Run redistribution analysis for this medicine and pre-approve a safety-stock "
            "procurement buffer before stock reaches the reorder point."
        )
    if risk_level == "Medium":
        return (
            "Keep the medicine under weekly review and place a routine purchase order sized to "
            "the planning period plus safety stock."
        )
    return "No action required; coverage is above the reorder point."


def _gather_context(db: Session, facility_id: Optional[int] = None) -> Dict[str, Any]:
    if db.query(Prediction).count() == 0:
        run_predictions(db, facility_id=facility_id)

    pred_q = db.query(Prediction).join(Facility).join(Medicine)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)

    critical_preds = (
        pred_q.filter(Prediction.risk_level.in_(["Critical", "High"]))
        .order_by(Prediction.days_of_stock.asc())
        .limit(8)
        .all()
    )

    expiry_info = get_expiry_overview(db, facility_id=facility_id)
    expiring_soon = [
        b for b in expiry_info["at_risk_batches"] if b["days_remaining"] > 0
    ][:6]

    redist_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "redistribution",
        Recommendation.status == "pending",
    )
    proc_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "procurement",
        Recommendation.status == "pending",
    )
    if facility_id is not None:
        # Scoped users (and the Gemini prompt built from this context) must
        # never see other facilities' pending recommendations.
        redist_q = redist_q.filter(
            or_(Recommendation.facility_id == facility_id, Recommendation.source_facility_id == facility_id)
        )
        proc_q = proc_q.filter(Recommendation.facility_id == facility_id)
    redist_recs = redist_q.limit(6).all()
    proc_recs = proc_q.limit(6).all()

    fac_map, med_map = get_facility_and_medicine_maps(db)

    # Enrich each critical shortage with usable stock, confirmed incoming POs and a
    # real +30% surge projection (evaluate_stockout credits incoming deliveries),
    # so the deterministic surge answer never relies on a back-of-envelope ratio.
    ref_date = date.today()
    lead_time = get_average_lead_time(db)
    critical_shortages: List[Dict[str, Any]] = []
    for p in critical_preds:
        med = med_map.get(p.medicine_id)
        inv = (
            db.query(Inventory)
            .filter(Inventory.facility_id == p.facility_id, Inventory.medicine_id == p.medicine_id)
            .first()
        )
        usable = get_usable_stock(db, inv, ref_date) if inv else 0
        incoming = [
            IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity)
            for po in db.query(PurchaseOrder)
            .filter(
                PurchaseOrder.facility_id == p.facility_id,
                PurchaseOrder.medicine_id == p.medicine_id,
                PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
                PurchaseOrder.expected_delivery_date >= ref_date,
            )
            .all()
        ]
        surge = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=round(p.predicted_daily_demand * 1.3, 2),
            lead_time_days=lead_time,
            safety_stock=med.minimum_safety_stock if med else 0,
            ref_date=ref_date,
            criticality=med.criticality if med else "Essential",
            incoming_orders=incoming,
        )
        critical_shortages.append(
            {
                "facility": p.facility_id,
                "facility_name": fac_map[p.facility_id].facility_name if p.facility_id in fac_map else "Unknown",
                "medicine_name": med.medicine_name if med else "Unknown",
                "daily_demand": p.predicted_daily_demand,
                "days_of_stock": p.days_of_stock,
                "risk_level": p.risk_level,
                "stockout_date": str(p.predicted_stockout_date) if p.predicted_stockout_date else None,
                "contributing_factors": p.contributing_factors
                or "Risk derived from projected demand against usable stock and supplier lead time.",
                "recommended_action": supply_chain_action(p.risk_level),
                "usable_stock": usable,
                "incoming_orders": [
                    {"delivery_date": str(o.delivery_date), "quantity": o.quantity} for o in incoming
                ],
                "surge_30": {
                    "daily_demand": surge.average_daily_demand,
                    "days_of_stock": surge.days_of_stock,
                    "predicted_stockout_date": str(surge.predicted_stockout_date)
                    if surge.predicted_stockout_date
                    else None,
                    "risk_level": surge.risk_level,
                },
            }
        )

    return {
        "critical_shortages": critical_shortages,
        "affected_facilities": sorted(
            {
                fac_map[p.facility_id].facility_name
                for p in critical_preds
                if p.facility_id in fac_map
            }
        ),
        "expiring_batches": [
            {
                "batch_number": b["batch_number"],
                "facility_name": b["facility_name"],
                "medicine_name": b["medicine_name"],
                "quantity": b["quantity"],
                "days_remaining": b["days_remaining"],
                "quantity_at_risk": b["quantity_at_risk"],
                "recommended_action": b["recommended_action"],
                "action_rationale": b["action_rationale"],
            }
            for b in expiring_soon
        ],
        "pending_redistributions": [
            {
                "quantity": r.recommended_quantity,
                "priority": r.priority,
                "explanation": r.explanation,
                "facility_id": r.facility_id,
                "facility_name": fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                "source_facility_id": r.source_facility_id,
                "source_facility_name": (
                    fac_map[r.source_facility_id].facility_name if r.source_facility_id in fac_map else None
                ),
                "medicine_name": med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
            }
            for r in redist_recs
        ],
        "pending_procurements": [
            {
                "facility_id": r.facility_id,
                "facility_name": fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                "medicine_id": r.medicine_id,
                "medicine_name": med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
                "quantity": r.recommended_quantity,
                "estimated_cost": r.estimated_cost,
                "explanation": r.explanation,
            }
            for r in proc_recs
        ],
    }


def _deterministic_answer(question: str, ctx: Dict[str, Any]) -> str:
    q = question.lower()

    if "expir" in q:
        batches = ctx["expiring_batches"]
        if not batches:
            return "No non-expired batches are currently flagged as approaching expiry."
        lines = ["**Medicines Approaching Expiry (FEFO Analysis):**"]
        for b in batches[:5]:
            lines.append(
                f"- **{b['medicine_name']}** at {b['facility_name']} (Batch `{b['batch_number']}`): "
                f"{b['quantity']} units expiring in **{b['days_remaining']} days** ({b['quantity_at_risk']} units at risk). "
                f"Recommended action: {b.get('recommended_action', '')} — {b.get('action_rationale', '')}"
            )
        return "\n".join(lines)

    if "redistribut" in q or "surplus" in q or "transfer" in q:
        reds = ctx["pending_redistributions"]
        if not reds:
            return "No pending redistribution proposals found. Run Redistribution Analysis to match surplus hubs with at-risk facilities."
        lines = ["**Prioritized Redistribution Opportunities:**"]
        for r in reds[:5]:
            lines.append(f"- **[{r['priority'].upper()}]** Transfer **{r['quantity']} units**: {r['explanation']}")
        lines.append("\n*All transfers require authorized human approval before dispatch.*")
        return "\n".join(lines)

    if "purchas" in q or "procure" in q or "buy" in q:
        procs = ctx["pending_procurements"]
        if not procs:
            return "No pending procurement recommendations found. Run Procurement Planning to calculate 30-day order quantities."
        lines = ["**Recommended Procurement Actions:**"]
        for p in procs[:5]:
            cost_str = f" (Est. ₹{p['estimated_cost']:,.0f})" if p["estimated_cost"] else ""
            lines.append(f"- Order **{p['quantity']} units**{cost_str}: {p['explanation']}")
        return "\n".join(lines)

    if "30%" in q or "increase" in q or "simulat" in q:
        shortages = ctx["critical_shortages"]
        if not shortages:
            return "No critical shortages found to model a 30% demand surge."
        top = shortages[0]
        surge = top.get("surge_30") or {}
        new_demand = surge.get("daily_demand", round(top["daily_demand"] * 1.3, 2))
        # surge_30 is a real evaluate_stockout projection (incoming POs credited);
        # the ratio fallback only serves hand-built contexts without that field.
        new_dos = surge.get("days_of_stock", round(top["days_of_stock"] / 1.3, 1))
        surge_date = surge.get("predicted_stockout_date")
        surge_line = f" (~{new_dos} days of stock" + (f", stockout {surge_date}" if surge_date else "") + ")"
        return (
            f"**30% Demand Surge Impact (Top At-Risk Item):**\n"
            f"- **Facility:** {top['facility_name']}\n"
            f"- **Medicine:** {top['medicine_name']}\n"
            f"- **Current Demand:** {top['daily_demand']}/day ({top['days_of_stock']} days of stock)\n"
            f"- **Simulated (+30%) Demand:** {new_demand}/day{surge_line}\n"
            f"- **Recommended Action:** Use the Interactive What-If Simulation module to test full network redistribution and procurement impact."
        )

    # Default: Stockout & Risk summary (Why + Affected Facilities + Action)
    shortages = ctx["critical_shortages"]
    if not shortages:
        return "All monitored facilities currently have healthy inventory coverage with no critical stockout risks."
    lines = ["**Facilities & Medicines at Highest Stockout Risk:**"]
    for s in shortages[:5]:
        lines.append(
            f"- **{s['medicine_name']}** at **{s['facility_name']}**: "
            f"**{s['risk_level']} Risk** — {s['days_of_stock']} days of stock left "
            f"(Demand: {s['daily_demand']}/day, Stockout: {s['stockout_date'] or 'N/A'}).\n"
            f"  - **Why:** {s['contributing_factors']}\n"
            f"  - **Recommended action:** {s['recommended_action']}"
        )
    if ctx.get("affected_facilities"):
        lines.append(
            "\n**Affected facilities:** " + ", ".join(ctx["affected_facilities"])
        )
    lines.append("\n**Network-level action:** Review Smart Redistribution proposals first; initiate Procurement where no safe donor exists.")
    return "\n".join(lines)


def _collect_context_numbers(node: Any, allowed: List[float]) -> None:
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        allowed.append(float(node))
    elif isinstance(node, str):
        for token in re.findall(r"\d+(?:\.\d+)?", node.replace(",", "")):
            allowed.append(float(token))
    elif isinstance(node, dict):
        for value in node.values():
            _collect_context_numbers(value, allowed)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _collect_context_numbers(value, allowed)


def _gemini_answer_is_grounded(text: Any, ctx: Dict[str, Any], question: str) -> bool:
    """Post-generation grounding guard for the optional Gemini path.

    The LLM may only narrate verified context: every numeric claim in its answer
    must appear in the structured context (or the question itself). Empty,
    unparseable, or numerically ungrounded answers fall back to the
    deterministic template, whose numbers come straight from the database.
    """
    if not isinstance(text, str) or not text.strip():
        return False
    allowed: List[float] = []
    _collect_context_numbers(ctx, allowed)
    _collect_context_numbers(question, allowed)
    for token in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        try:
            value = float(token.replace(",", ""))
        except ValueError:
            return False
        if not any(abs(value - known) <= max(0.011, abs(known) * 0.005) for known in allowed):
            return False
    return True


def answer_assistant_query(
    db: Session,
    question: str,
    facility_id: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_settings()
    ctx = _gather_context(db, facility_id=facility_id)
    disclaimer = (
        "Decision-support only based on simulated supply-chain data. "
        "Does not provide patient-specific clinical advice or prescribing guidance."
    )

    gemini_key = (settings.GEMINI_API_KEY or "").strip()
    if gemini_key:
        system_prompt = (
            "You are ZeroOut, a healthcare supply-chain intelligence assistant. "
            "Answer the administrator's question using ONLY the verified JSON data provided below. "
            "Never invent quantities, dates, facilities, or medicines. "
            "Never give patient-specific treatment advice, prescribe medicines, or suggest clinical substitutions. "
            "Structure your answer with: Relevant Facility, Relevant Medicine, Supporting Inventory Data, and Recommended Action.\n\n"
            f"VERIFIED_DATA:\n{ctx}"
        )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.GEMINI_MODEL}:generateContent"
        )
        payload = {
            "contents": [
                {"role": "user", "parts": [{"text": f"{system_prompt}\n\nQuestion: {question}"}]}
            ],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 600},
        }
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    url,
                    json=payload,
                    headers={"x-goog-api-key": gemini_key},
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                if _gemini_answer_is_grounded(text, ctx, question):
                    return {
                        "answer": text,
                        "provider": f"Gemini ({settings.GEMINI_MODEL})",
                        "supporting_data": ctx,
                        "disclaimer": disclaimer,
                    }
                # Ungrounded or empty LLM output: fall through to the
                # deterministic template built only from verified ctx values.
        except Exception:
            pass

    return {
        "answer": _deterministic_answer(question, ctx),
        "provider": "Deterministic Supply-Chain Engine",
        "supporting_data": ctx,
        "disclaimer": disclaimer,
    }
