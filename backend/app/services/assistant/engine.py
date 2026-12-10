"""Deterministic answer engine, typed grounding and Gemini orchestration."""

import logging
from typing import TypedDict

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.schemas.assistant import AssistantContext, CriticalShortageInfo
from app.services.assistant.context import _gather_context, supply_chain_action
from app.services.assistant.entities import AssistantEntities, extract_entities
from app.services.assistant.grounding import _gemini_answer_is_grounded, _normalize_ctx
from app.services.assistant.intent import Intent, classify_intent

logger = logging.getLogger("zeroout.assistant")

__all__ = [
    "AssistantResult",
    "_deterministic_answer",
    "_gemini_answer_is_grounded",
    "answer_assistant_query",
    "supply_chain_action",
]


def _filter_shortages(ctx: AssistantContext, entities: AssistantEntities) -> list[CriticalShortageInfo]:
    """Shortages filtered to the extracted medicine/facility entities when present."""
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


# Evidence rows rendered per answer section.
ANSWER_LIST_LIMIT = 5
# Surge percent assumed when the question does not state one.
DEFAULT_SURGE_PERCENT = 30.0


def _format_expiry_answer(context: AssistantContext, entities: AssistantEntities) -> str:
    """FEFO expiry answer: entity-filtered at-risk batches with recommended actions."""
    batches = context.expiring_batches
    if entities.medicine_name:
        matched = [b for b in batches if b.medicine_name == entities.medicine_name]
        if matched:
            batches = matched
    if entities.facility_name:
        matched = [b for b in batches if b.facility_name == entities.facility_name]
        if matched:
            batches = matched
    if not batches:
        return "No non-expired batches are currently flagged as approaching expiry."
    lines = ["**Medicines Approaching Expiry (FEFO Analysis):**"]
    for b in batches[:ANSWER_LIST_LIMIT]:
        lines.append(
            f"- **{b.medicine_name}** at {b.facility_name} (Batch `{b.batch_number}`): "
            f"{b.quantity} units expiring in **{b.days_remaining} days** ({b.quantity_at_risk} units at risk). "
            f"Recommended action: {b.recommended_action} — {b.action_rationale}"
        )
    return "\n".join(lines)


def _format_redistribution_answer(context: AssistantContext, entities: AssistantEntities) -> str:
    """Pending redistribution proposals answer (entity context unused)."""
    reds = context.pending_redistributions
    if not reds:
        return (
            "No pending redistribution proposals found. "
            "Run Redistribution Analysis to match surplus hubs with at-risk facilities."
        )
    lines = ["**Prioritized Redistribution Opportunities:**"]
    for r in reds[:ANSWER_LIST_LIMIT]:
        lines.append(f"- **[{r.priority.upper()}]** Transfer **{r.quantity} units**: {r.explanation}")
    lines.append("\n*All transfers require authorized human approval before dispatch.*")
    return "\n".join(lines)


def _format_procurement_answer(context: AssistantContext, entities: AssistantEntities) -> str:
    """Pending procurement recommendations answer (entity context unused)."""
    procs = context.pending_procurements
    if not procs:
        return (
            "No pending procurement recommendations found. "
            "Run Procurement Planning to calculate 30-day order quantities."
        )
    lines = ["**Recommended Procurement Actions:**"]
    for p in procs[:ANSWER_LIST_LIMIT]:
        cost_str = f" (Est. ₹{p.estimated_cost:,.0f})" if p.estimated_cost else ""
        lines.append(f"- Order **{p.quantity} units**{cost_str}: {p.explanation}")
    return "\n".join(lines)


def _format_surge_answer(context: AssistantContext, entities: AssistantEntities) -> str:
    """What-if surge answer for the top at-risk item (real +30% projection or ratio)."""
    shortages = _filter_shortages(context, entities)
    percent = entities.surge_percent if entities.surge_percent is not None else DEFAULT_SURGE_PERCENT
    if not shortages:
        return f"No critical shortages found to model a {percent:g}% demand surge."
    pct_label = f"{percent:g}%"
    top = shortages[0]
    if percent == DEFAULT_SURGE_PERCENT and top.surge_30 is not None:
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
        f"- **Recommended Action:** Use the Interactive What-If Simulation module to "
        f"test full network redistribution and procurement impact."
    )


def _format_stockout_answer(context: AssistantContext, entities: AssistantEntities) -> str:
    """Stockout-risk summary: WHY, affected facilities, and recommended action."""
    shortages = _filter_shortages(context, entities)
    if not shortages:
        return "All monitored facilities currently have healthy inventory coverage with no critical stockout risks."
    lines = ["**Facilities & Medicines at Highest Stockout Risk:**"]
    for s in shortages[:ANSWER_LIST_LIMIT]:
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
    lines.append(
        "\n**Network-level action:** Review Smart Redistribution proposals first; "
        "initiate Procurement where no safe donor exists."
    )
    return "\n".join(lines)


# Per-intent deterministic formatters; STOCKOUT_RISK / GENERAL_OVERVIEW use the risk summary.
_INTENT_FORMATTERS = {
    Intent.EXPIRY: _format_expiry_answer,
    Intent.REDISTRIBUTION: _format_redistribution_answer,
    Intent.PROCUREMENT: _format_procurement_answer,
    Intent.SURGE_SIMULATION: _format_surge_answer,
}


def _deterministic_answer(
    question: str,
    ctx: AssistantContext | dict[str, object],
    intent: Intent | None = None,
    entities: AssistantEntities | None = None,
) -> str:
    """
    Build WHY / affected facilities / recommended action from typed context.

    Every number and batch action comes verbatim from stored records
    (contributing_factors, recommended_action, surge projection), so the
    fallback answer is grounded by construction with no model call.
    """
    context = _normalize_ctx(ctx)
    resolved_intent = intent or classify_intent(question)
    resolved_entities = entities or extract_entities(question, context)
    formatter = _INTENT_FORMATTERS.get(resolved_intent, _format_stockout_answer)
    return formatter(context, resolved_entities)


class AssistantResult(TypedDict):
    """Answer envelope: text, provider label, structured evidence, disclaimer, routed intent/entities."""
    answer: str
    provider: str
    supporting_data: AssistantContext
    disclaimer: str
    intent: str
    matched_facility_name: str | None
    matched_medicine_name: str | None


def _try_gemini_answer(
    question: str,
    ctx: AssistantContext,
    intent: Intent,
    entities: AssistantEntities,
    disclaimer: str,
) -> AssistantResult | None:
    """Attempt the optional Gemini narrative; return a grounded result or None to fall back."""
    settings = get_settings()
    gemini_key = (settings.GEMINI_API_KEY or "").strip()
    if not gemini_key:
        return None
    system_prompt = (
        "You are ZeroOut, a healthcare supply-chain intelligence assistant. "
        "Answer the administrator's question using ONLY the verified JSON data provided below. "
        "Never invent quantities, dates, facilities, or medicines. "
        "Never give patient-specific treatment advice, prescribe medicines, or suggest clinical substitutions. "
        "Structure your answer with: Relevant Facility, Relevant Medicine, "
        "Supporting Inventory Data, and Recommended Action.\n\n"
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
    return None


def answer_assistant_query(
    db: Session,
    question: str,
    facility_id: int | None = None,
) -> AssistantResult:
    """
    Answer a supply-chain question with live evidence and typed grounding.

    Gathers scoped context, routes intent/entities, tries the optional
    Gemini narrative (header-carried key), verifies it against typed
    context numbers/names, and falls back to the deterministic template
    on any failure or ungrounded claim.
    """
    ctx = _gather_context(db, facility_id=facility_id)
    intent = classify_intent(question)
    entities = extract_entities(question, ctx)
    disclaimer = (
        "Decision-support only based on simulated supply-chain data. "
        "Does not provide patient-specific clinical advice or prescribing guidance."
    )

    gemini_result = _try_gemini_answer(question, ctx, intent, entities, disclaimer)
    if gemini_result is not None:
        return gemini_result

    return {
        "answer": _deterministic_answer(question, ctx, intent=intent, entities=entities),
        "provider": "Deterministic Supply-Chain Engine",
        "supporting_data": ctx,
        "disclaimer": disclaimer,
        "intent": intent.value,
        "matched_facility_name": entities.facility_name,
        "matched_medicine_name": entities.medicine_name,
    }
