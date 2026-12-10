"""Typed grounding verification for optional LLM answers (from engine)."""

import re

from app.schemas.assistant import AssistantContext
from app.services.assistant.intent import _PERCENT_RE


def _normalize_ctx(ctx: AssistantContext | dict[str, object]) -> AssistantContext:
    """Accept an AssistantContext or plain dict (tests) and return a typed context."""
    if isinstance(ctx, AssistantContext):
        return ctx
    return AssistantContext.model_validate(ctx)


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


