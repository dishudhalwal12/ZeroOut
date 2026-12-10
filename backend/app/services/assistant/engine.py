"""Deterministic answer engine, typed grounding and Gemini orchestration."""

import logging
import re
from typing import TypedDict

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.schemas.assistant import AssistantContext, CriticalShortageInfo
from app.services.assistant.context import _gather_context, supply_chain_action
from app.services.assistant.entities import AssistantEntities, extract_entities
from app.services.assistant.intent import _PERCENT_RE, Intent, classify_intent

logger = logging.getLogger("zeroout.assistant")

__all__ = [
    "AssistantResult",
    "_deterministic_answer",
    "_gemini_answer_is_grounded",
    "answer_assistant_query",
    "supply_chain_action",
]


def _normalize_ctx(ctx: AssistantContext | dict[str, object]) -> AssistantContext:
    """Accept an AssistantContext or plain dict (tests) and return a typed context."""
    if isinstance(ctx, AssistantContext):
        return ctx
    return AssistantContext.model_validate(ctx)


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


def _collect_typed_numbers(node: object, key: str | None, allowed: list[float]) -> None:
    """Recursively collect numeric values stored under whitelisted context keys."""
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


def _typed_context_numbers(ctx: AssistantContext) -> list[float]:
    """All whitelisted numeric evidence values that may ground an LLM claim."""
    allowed: list[float] = []
    _collect_typed_numbers(ctx.model_dump(mode="json"), None, allowed)
    return allowed


def _grounded_names_ok(text: str, ctx: AssistantContext) -> bool:
    """Reject answers citing facilities/medicines outside the scoped context.

    Facility mentions like "Facility B" and medicine mentions like
    "Medicine X" must be prefixes of a facility/medicine name present in
    the caller's scoped context; fabricated names (e.g. "Facility Z")
    fail grounding and the deterministic engine answers instead.
    """
    lowered = text.lower()
    facility_names = [n.lower() for n in _context_facility_names(ctx)]
    for token in re.findall(r"facility\s+[a-z]\b", lowered):
        if not any(name.startswith(token) or token in name for name in facility_names):
            return False
    medicine_names = [n.lower() for n in _context_medicine_names(ctx)]
    for token in re.findall(r"medicine\s+[a-z]\b", lowered):
        if not any(token in name for name in medicine_names):
            return False
    return True


def _context_facility_names(ctx: AssistantContext) -> list[str]:
    """Facility names present in the context evidence."""
    names = [s.facility_name for s in ctx.critical_shortages]
    names.extend(ctx.affected_facilities)
    names.extend(b.facility_name for b in ctx.expiring_batches)
    names.extend(r.facility_name for r in ctx.pending_redistributions)
    names.extend(p.facility_name for p in ctx.pending_procurements)
    return [n for n in names if n]


def _context_medicine_names(ctx: AssistantContext) -> list[str]:
    """Medicine names present in the context evidence."""
    names = [s.medicine_name for s in ctx.critical_shortages]
    names.extend(b.medicine_name for b in ctx.expiring_batches)
    names.extend(r.medicine_name for r in ctx.pending_redistributions)
    names.extend(p.medicine_name for p in ctx.pending_procurements)
    return [n for n in names if n]


def _gemini_answer_is_grounded(
    text: object,
    ctx: AssistantContext | dict[str, object],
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
    if not _grounded_names_ok(text, context):
        return False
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
    """Answer envelope: text, provider label, structured evidence, disclaimer, routed intent/entities."""
    answer: str
    provider: str
    supporting_data: AssistantContext
    disclaimer: str
    intent: str
    matched_facility_name: str | None
    matched_medicine_name: str | None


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
