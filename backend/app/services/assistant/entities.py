"""Facility/medicine entity extraction against live assistant context."""

from dataclasses import dataclass

from app.schemas.assistant import AssistantContext
from app.services.assistant.intent import _PERCENT_RE


@dataclass(frozen=True)
class AssistantEntities:
    """Entities extracted from a question: facility, medicine, and optional surge percent."""
    facility_name: str | None = None
    medicine_name: str | None = None
    surge_percent: float | None = None


# Weighted phrase evidence per intent. Multi-word phrases score higher than


def _candidate_facility_names(ctx: AssistantContext) -> list[str]:
    """Deduplicated facility names mentioned anywhere in the gathered context."""
    names: list[str] = []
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


def _candidate_medicine_names(ctx: AssistantContext) -> list[str]:
    """Deduplicated medicine names mentioned anywhere in the gathered context."""
    names: list[str] = []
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


def _match_entity(question_lower: str, candidates: list[str]) -> str | None:
    """Longest candidate occurring in the lowercased question (most specific name wins), else None."""
    matches = [c for c in candidates if c.lower() in question_lower]
    if not matches:
        return None
    # Longest match wins so "Facility A - Apex Metro Medical Center" beats "Facility A".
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


