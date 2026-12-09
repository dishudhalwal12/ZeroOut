"""Assistant service: structured intent routing + typed grounding.

Requests are classified by a deterministic weighted Intent classifier and
facility/medicine entities are extracted by matching live context records
(not naive substring checks such as ``"expir" in q``). The optional Gemini
path is only accepted when every numeric claim in its answer appears in a
whitelisted typed numeric context field (or as a percentage in the
question); otherwise the deterministic template answer is used.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Dict, List, Optional, Tuple, TypedDict, Union

import httpx
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.core.config import get_settings
from app.models import Facility, Inventory, Medicine, Prediction, PurchaseOrder, Recommendation
from app.schemas.assistant import (
    AssistantContext,
    CriticalShortageInfo,
    ExpiringBatchInfo,
    IncomingOrderInfo,
    PendingProcurementInfo,
    PendingRedistributionInfo,
    SurgeInfo,
)
from app.services._common import get_average_lead_time, get_usable_stock
from app.services.expiry_service import get_expiry_overview
from app.services.predictions_service import run_predictions
from app.utils.queries import get_facility_and_medicine_maps

logger = logging.getLogger("zeroout.assistant")


class Intent(str, Enum):
    STOCKOUT_RISK = "stockout_risk"
    EXPIRY = "expiry"
    REDISTRIBUTION = "redistribution"
    PROCUREMENT = "procurement"
    SURGE_SIMULATION = "surge_simulation"
    GENERAL_OVERVIEW = "general_overview"


@dataclass(frozen=True)
class AssistantEntities:
    facility_name: Optional[str] = None
    medicine_name: Optional[str] = None
    surge_percent: Optional[float] = None


# Weighted phrase evidence per intent. Multi-word phrases score higher than
# single keywords; intent is decided by the highest total, with a fixed
# tie-break priority (surge > expiry > redistribution > procurement >
# stockout > general) so classification is fully deterministic.
INTENT_EVIDENCE: Dict[Intent, Dict[str, float]] = {
    Intent.STOCKOUT_RISK: {
        "stockout": 3.0,
        "run out": 3.0,
        "running out": 3.0,
        "shortage": 2.0,
        "shortages": 2.0,
        "low stock": 2.0,
        "days of stock": 2.0,
        "at risk": 1.5,
        "risk": 1.0,
        "critical": 1.0,
    },
    Intent.EXPIRY: {
        "approaching expiry": 4.0,
        "near expiry": 4.0,
        "expiring": 3.0,
        "expire": 3.0,
        "expiry": 3.0,
        "expired": 3.0,
        "wastage": 2.0,
        "fefo": 2.0,
        "shelf life": 2.0,
    },
    Intent.REDISTRIBUTION: {
        "redistribut": 3.0,
        "transferable surplus": 4.0,
        "surplus": 2.5,
        "transfer": 2.5,
        "donor": 2.0,
        "move stock": 2.0,
        "share stock": 1.5,
    },
    Intent.PROCUREMENT: {
        "procure": 3.0,
        "procurement": 3.0,
        "purchase": 2.5,
        "buy": 1.5,
        "order more": 2.0,
        "requisition": 2.0,
        "supplier": 1.5,
    },
    Intent.SURGE_SIMULATION: {
        "what if": 3.0,
        "what happens if": 3.0,
        "simulat": 3.0,
        "surge": 3.0,
        "scenario": 2.0,
        "demand increases": 3.0,
        "demand rises": 2.5,
        "increase by": 2.0,
        "increases by": 2.0,
        "double": 1.5,
    },
    Intent.GENERAL_OVERVIEW: {
        "overview": 2.0,
        "summary": 2.0,
        "summarize": 2.0,
        "status": 1.0,
        "situation": 1.0,
        "network": 1.0,
        "report": 1.0,
    },
}

_TIE_BREAK: Tuple[Intent, ...] = (
    Intent.SURGE_SIMULATION,
    Intent.EXPIRY,
    Intent.REDISTRIBUTION,
    Intent.PROCUREMENT,
    Intent.STOCKOUT_RISK,
    Intent.GENERAL_OVERVIEW,
)

_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def classify_intent(question: str) -> Intent:
    """Deterministic weighted intent classification for ``question``."""
    q = question.lower()
    scores: Dict[Intent, float] = {intent: 0.0 for intent in INTENT_EVIDENCE}
    for intent, phrases in INTENT_EVIDENCE.items():
        for phrase, weight in phrases.items():
            if phrase in q:
                scores[intent] += weight
    if _PERCENT_RE.search(q):
        scores[Intent.SURGE_SIMULATION] += 1.5
    best_score = max(scores.values()) if scores else 0.0
    if best_score <= 0:
        return Intent.GENERAL_OVERVIEW
    for intent in _TIE_BREAK:
        if scores[intent] == best_score:
            return intent
    return Intent.GENERAL_OVERVIEW


def _candidate_facility_names(ctx: AssistantContext) -> List[str]:
    names: List[str] = []
    seen: set[str] = set()
    candidates = (
        [s.facility_name for s in ctx.critical_shortages]
        + list(ctx.affected_facilities)
        + [b.facility_name for b in ctx.expiring_batches]
        + [r.facility_name for r in ctx.pending_redistributions]
        + [p.facility_name for p in ctx.pending_procurements]
    )
    for name in candidates:
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


def _candidate_medicine_names(ctx: AssistantContext) -> List[str]:
    names: List[str] = []
    seen: set[str] = set()
    candidates = (
        [s.medicine_name for s in ctx.critical_shortages]
        + [b.medicine_name for b in ctx.expiring_batches]
        + [r.medicine_name for r in ctx.pending_redistributions]
        + [p.medicine_name for p in ctx.pending_procurements]
    )
    for name in candidates:
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


def _match_entity(question_lower: str, candidates: List[str]) -> Optional[str]:
    matches = [c for c in candidates if c.lower() in question_lower]
    if not matches:
        return None
    # Longest match wins so "Facility A - City General Hospital" beats "Facility A".
    return max(matches, key=len)


def extract_entities(question: str, ctx: AssistantContext) -> AssistantEntities:
    """Match facility/medicine mentions in ``question`` against live ctx records."""
    q = question.lower()
    percent_match = _PERCENT_RE.search(question)
    surge_percent = float(percent_match.group(1)) if percent_match else None
    return AssistantEntities(
        facility_name=_match_entity(q, _candidate_facility_names(ctx)),
        medicine_name=_match_entity(q, _candidate_medicine_names(ctx)),
        surge_percent=surge_percent,
    )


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


def _gather_context(db: Session, facility_id: Optional[int] = None) -> AssistantContext:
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
    critical_shortages: List[CriticalShortageInfo] = []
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
            CriticalShortageInfo(
                facility=p.facility_id,
                facility_name=fac_map[p.facility_id].facility_name if p.facility_id in fac_map else "Unknown",
                medicine_name=med.medicine_name if med else "Unknown",
                daily_demand=p.predicted_daily_demand,
                days_of_stock=p.days_of_stock,
                risk_level=p.risk_level,
                stockout_date=str(p.predicted_stockout_date) if p.predicted_stockout_date else None,
                contributing_factors=p.contributing_factors
                or "Risk derived from projected demand against usable stock and supplier lead time.",
                recommended_action=supply_chain_action(p.risk_level),
                usable_stock=usable,
                incoming_orders=[
                    IncomingOrderInfo(delivery_date=str(o.delivery_date), quantity=o.quantity) for o in incoming
                ],
                surge_30=SurgeInfo(
                    daily_demand=surge.average_daily_demand,
                    days_of_stock=surge.days_of_stock,
                    predicted_stockout_date=str(surge.predicted_stockout_date)
                    if surge.predicted_stockout_date
                    else None,
                    risk_level=surge.risk_level,
                ),
            )
        )

    return AssistantContext(
        critical_shortages=critical_shortages,
        affected_facilities=sorted(
            {
                fac_map[p.facility_id].facility_name
                for p in critical_preds
                if p.facility_id in fac_map
            }
        ),
        expiring_batches=[
            ExpiringBatchInfo(
                batch_number=b["batch_number"],
                facility_name=b["facility_name"],
                medicine_name=b["medicine_name"],
                quantity=b["quantity"],
                days_remaining=b["days_remaining"],
                quantity_at_risk=b["quantity_at_risk"],
                recommended_action=b["recommended_action"],
                action_rationale=b["action_rationale"],
            )
            for b in expiring_soon
        ],
        pending_redistributions=[
            PendingRedistributionInfo(
                quantity=r.recommended_quantity,
                priority=r.priority,
                explanation=r.explanation,
                facility_id=r.facility_id,
                facility_name=fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                source_facility_id=r.source_facility_id,
                source_facility_name=(
                    fac_map[r.source_facility_id].facility_name if r.source_facility_id in fac_map else None
                ),
                medicine_name=med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
            )
            for r in redist_recs
        ],
        pending_procurements=[
            PendingProcurementInfo(
                facility_id=r.facility_id,
                facility_name=fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                medicine_id=r.medicine_id,
                medicine_name=med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
                quantity=r.recommended_quantity,
                estimated_cost=r.estimated_cost,
                explanation=r.explanation,
            )
            for r in proc_recs
        ],
    )


def _normalize_ctx(ctx: Union[AssistantContext, Dict[str, object]]) -> AssistantContext:
    if isinstance(ctx, AssistantContext):
        return ctx
    return AssistantContext.model_validate(ctx)


def _filter_shortages(ctx: AssistantContext, entities: AssistantEntities) -> List[CriticalShortageInfo]:
    result = ctx.critical_shortages
    if entities.medicine_name:
        matched = [s for s in result if s.medicine_name == entities.medicine_name]
        if matched:
            result = matched
    if entities.facility_name:
        matched = [s for s in result if s.facility_name == entities.facility_name]
        if matched:
            result = matched
    return result


def _deterministic_answer(
    question: str,
    ctx: Union[AssistantContext, Dict[str, object]],
    intent: Optional[Intent] = None,
    entities: Optional[AssistantEntities] = None,
) -> str:
    context = _normalize_ctx(ctx)
    resolved_intent = intent or classify_intent(question)
    resolved_entities = entities or extract_entities(question, context)

    if resolved_intent == Intent.EXPIRY:
        batches = context.expiring_batches
        if resolved_entities.medicine_name:
            matched = [b for b in batches if b.medicine_name == resolved_entities.medicine_name]
            if matched:
                batches = matched
        if resolved_entities.facility_name:
            matched = [b for b in batches if b.facility_name == resolved_entities.facility_name]
            if matched:
                batches = matched
        if not batches:
            return "No non-expired batches are currently flagged as approaching expiry."
        lines = ["**Medicines Approaching Expiry (FEFO Analysis):**"]
        for b in batches[:5]:
            lines.append(
                f"- **{b.medicine_name}** at {b.facility_name} (Batch `{b.batch_number}`): "
                f"{b.quantity} units expiring in **{b.days_remaining} days** ({b.quantity_at_risk} units at risk). "
                f"Recommended action: {b.recommended_action} — {b.action_rationale}"
            )
        return "\n".join(lines)

    if resolved_intent == Intent.REDISTRIBUTION:
        reds = context.pending_redistributions
        if not reds:
            return "No pending redistribution proposals found. Run Redistribution Analysis to match surplus hubs with at-risk facilities."
        lines = ["**Prioritized Redistribution Opportunities:**"]
        for r in reds[:5]:
            lines.append(f"- **[{r.priority.upper()}]** Transfer **{r.quantity} units**: {r.explanation}")
        lines.append("\n*All transfers require authorized human approval before dispatch.*")
        return "\n".join(lines)

    if resolved_intent == Intent.PROCUREMENT:
        procs = context.pending_procurements
        if not procs:
            return "No pending procurement recommendations found. Run Procurement Planning to calculate 30-day order quantities."
        lines = ["**Recommended Procurement Actions:**"]
        for p in procs[:5]:
            cost_str = f" (Est. ₹{p.estimated_cost:,.0f})" if p.estimated_cost else ""
            lines.append(f"- Order **{p.quantity} units**{cost_str}: {p.explanation}")
        return "\n".join(lines)

    if resolved_intent == Intent.SURGE_SIMULATION:
        shortages = _filter_shortages(context, resolved_entities)
        percent = resolved_entities.surge_percent if resolved_entities.surge_percent is not None else 30.0
        if not shortages:
            return f"No critical shortages found to model a {percent:g}% demand surge."
        pct_label = f"{percent:g}%"
        top = shortages[0]
        if percent == 30.0 and top.surge_30 is not None:
            new_demand = top.surge_30.daily_demand
            new_dos = top.surge_30.days_of_stock
            surge_date = top.surge_30.predicted_stockout_date
        else:
            # Ratio projection for non-30% surges / contexts without surge_30.
            new_demand = round(top.daily_demand * (1.0 + percent / 100.0), 2)
            new_dos = round(top.days_of_stock / (1.0 + percent / 100.0), 1) if top.days_of_stock else 0.0
            surge_date = None
        surge_line = f" (~{new_dos} days of stock" + (f", stockout {surge_date}" if surge_date else "") + ")"
        return (
            f"**{pct_label} Demand Surge Impact (Top At-Risk Item):**\n"
            f"- **Facility:** {top.facility_name}\n"
            f"- **Medicine:** {top.medicine_name}\n"
            f"- **Current Demand:** {top.daily_demand}/day ({top.days_of_stock} days of stock)\n"
            f"- **Simulated (+{pct_label}) Demand:** {new_demand}/day{surge_line}\n"
            f"- **Recommended Action:** Use the Interactive What-If Simulation module to test full network redistribution and procurement impact."
        )

    # STOCKOUT_RISK and GENERAL_OVERVIEW both default to the risk summary.
    shortages = _filter_shortages(context, resolved_entities)
    if not shortages:
        return "All monitored facilities currently have healthy inventory coverage with no critical stockout risks."
    lines = ["**Facilities & Medicines at Highest Stockout Risk:**"]
    for s in shortages[:5]:
        lines.append(
            f"- **{s.medicine_name}** at **{s.facility_name}**: "
            f"**{s.risk_level} Risk** — {s.days_of_stock} days of stock left "
            f"(Demand: {s.daily_demand}/day, Stockout: {s.stockout_date or 'N/A'}).\n"
            f"  - **Why:** {s.contributing_factors}\n"
            f"  - **Recommended action:** {s.recommended_action}"
        )
    if context.affected_facilities:
        lines.append(
            "\n**Affected facilities:** " + ", ".join(context.affected_facilities)
        )
    lines.append("\n**Network-level action:** Review Smart Redistribution proposals first; initiate Procurement where no safe donor exists.")
    return "\n".join(lines)


# Only these typed numeric fields may ground a numeric claim in LLM output.
_TYPED_NUMERIC_KEYS = {
    "daily_demand",
    "days_of_stock",
    "usable_stock",
    "quantity",
    "days_remaining",
    "quantity_at_risk",
    "estimated_cost",
    "dos_low",
    "dos_high",
    "demand_low",
    "demand_high",
}


def _collect_typed_numbers(node: object, key: Optional[str], allowed: List[float]) -> None:
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        if key in _TYPED_NUMERIC_KEYS:
            allowed.append(float(node))
        return
    if isinstance(node, dict):
        for dict_key, value in node.items():
            _collect_typed_numbers(value, str(dict_key), allowed)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _collect_typed_numbers(value, key, allowed)


def _typed_context_numbers(ctx: AssistantContext) -> List[float]:
    allowed: List[float] = []
    _collect_typed_numbers(ctx.model_dump(mode="json"), None, allowed)
    return allowed


def _gemini_answer_is_grounded(
    text: object,
    ctx: Union[AssistantContext, Dict[str, object]],
    question: str,
) -> bool:
    """Post-generation grounding guard for the optional Gemini path.

    Every numeric claim in the LLM answer must appear in a whitelisted
    typed numeric context field, or as a percentage in the question.
    Strings (dates, IDs, batch numbers) are never scraped for numbers.
    """
    if not isinstance(text, str) or not text.strip():
        return False
    context = _normalize_ctx(ctx)
    allowed = _typed_context_numbers(context)
    for match in _PERCENT_RE.finditer(question):
        allowed.append(float(match.group(1)))
    for token in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        try:
            value = float(token.replace(",", ""))
        except ValueError:
            return False
        if not any(abs(value - known) <= max(0.011, abs(known) * 0.005) for known in allowed):
            return False
    return True


class AssistantResult(TypedDict):
    answer: str
    provider: str
    supporting_data: AssistantContext
    disclaimer: str
    intent: str
    matched_facility_name: Optional[str]
    matched_medicine_name: Optional[str]


def answer_assistant_query(
    db: Session,
    question: str,
    facility_id: Optional[int] = None,
) -> AssistantResult:
    settings = get_settings()
    ctx = _gather_context(db, facility_id=facility_id)
    intent = classify_intent(question)
    entities = extract_entities(question, ctx)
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
            f"VERIFIED_DATA:\n{ctx.model_dump(mode='json')}"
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
                        "intent": intent.value,
                        "matched_facility_name": entities.facility_name,
                        "matched_medicine_name": entities.medicine_name,
                    }
                logger.warning("Gemini answer failed typed grounding check; using deterministic answer.")
        except httpx.HTTPError as exc:
            logger.warning("Gemini request failed (%s); using deterministic answer.", exc)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("Malformed Gemini response (%s: %s); using deterministic answer.", type(exc).__name__, exc)

    return {
        "answer": _deterministic_answer(question, ctx, intent=intent, entities=entities),
        "provider": "Deterministic Supply-Chain Engine",
        "supporting_data": ctx,
        "disclaimer": disclaimer,
        "intent": intent.value,
        "matched_facility_name": entities.facility_name,
        "matched_medicine_name": entities.medicine_name,
    }
