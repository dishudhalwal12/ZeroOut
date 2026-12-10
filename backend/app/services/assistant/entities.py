"""Facility/medicine entity extraction against live assistant context."""

from dataclasses import dataclass
from typing import List, Optional

from app.schemas.assistant import AssistantContext
from app.services.assistant.intent import _PERCENT_RE


@dataclass(frozen=True)
class AssistantEntities:
    facility_name: Optional[str] = None
    medicine_name: Optional[str] = None
    surge_percent: Optional[float] = None


# Weighted phrase evidence per intent. Multi-word phrases score higher than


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


