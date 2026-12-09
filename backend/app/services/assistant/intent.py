"""Structured intent classification for assistant questions."""

import re
from enum import Enum

from typing import Dict, Tuple


class Intent(str, Enum):
    STOCKOUT_RISK = "stockout_risk"
    EXPIRY = "expiry"
    REDISTRIBUTION = "redistribution"
    PROCUREMENT = "procurement"
    SURGE_SIMULATION = "surge_simulation"
    GENERAL_OVERVIEW = "general_overview"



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


