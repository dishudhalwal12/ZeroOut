"""Structured intent classification for assistant questions."""

import difflib
import re
from enum import StrEnum


class Intent(StrEnum):
    """Assistant intent taxonomy routed by classify_intent."""
    STOCKOUT_RISK = "stockout_risk"
    EXPIRY = "expiry"
    REDISTRIBUTION = "redistribution"
    PROCUREMENT = "procurement"
    SURGE_SIMULATION = "surge_simulation"
    GENERAL_OVERVIEW = "general_overview"



# tie-break priority (surge > expiry > redistribution > procurement >
# stockout > general) so classification is fully deterministic.
INTENT_EVIDENCE: dict[Intent, dict[str, float]] = {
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

_TIE_BREAK: tuple[Intent, ...] = (
    Intent.SURGE_SIMULATION,
    Intent.EXPIRY,
    Intent.REDISTRIBUTION,
    Intent.PROCUREMENT,
    Intent.STOCKOUT_RISK,
    Intent.GENERAL_OVERVIEW,
)

_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")

_TOKEN_RE = re.compile(r"[a-z]+")

# Stemmed synonym cues for the fuzzy fallback (paraphrases whose wording
# shares no exact phrase with INTENT_EVIDENCE).
_FUZZY_SYNONYMS: dict[str, Intent] = {
    "outofstock": Intent.STOCKOUT_RISK,
    "low": Intent.STOCKOUT_RISK,
    "deplet": Intent.STOCKOUT_RISK,
    "expir": Intent.EXPIRY,
    "stale": Intent.EXPIRY,
    "wast": Intent.EXPIRY,
    "move": Intent.REDISTRIBUTION,
    "shift": Intent.REDISTRIBUTION,
    "balance": Intent.REDISTRIBUTION,
    "replenish": Intent.PROCUREMENT,
    "restock": Intent.PROCUREMENT,
    "hypothetical": Intent.SURGE_SIMULATION,
    "if": Intent.SURGE_SIMULATION,
}


def _stem(token: str) -> str:
    """Crude suffix stemmer sufficient for intent keyword matching."""
    t = token
    for suffix in ("ingly", "ing", "ies", "ied", "es", "ed", "s"):
        if t.endswith(suffix) and len(t) - len(suffix) >= 3:
            t = t[: -len(suffix)] + ("y" if suffix in ("ies", "ied") else "")
            break
    return t


def _fuzzy_scores(question: str) -> dict[Intent, float]:
    """Token-overlap + edit-distance fallback scores (zero heavy deps).

    Each token is stemmed and compared with every single-word intent
    keyword stem via difflib.SequenceMatcher; near matches (>= 0.85)
    add the keyword weight scaled by similarity, so misspellings like
    ``stokout``/``expriry``/``redistibute`` still route correctly.
    """
    scores: dict[Intent, float] = {intent: 0.0 for intent in INTENT_EVIDENCE}
    keywords: list[tuple[str, Intent, float]] = []
    for intent, phrases in INTENT_EVIDENCE.items():
        for phrase, weight in phrases.items():
            if " " not in phrase:
                keywords.append((_stem(phrase), intent, weight))
    for token in _TOKEN_RE.findall(question.lower()):
        stemmed = _stem(token)
        synonym_intent = _FUZZY_SYNONYMS.get(stemmed) or _FUZZY_SYNONYMS.get(token)
        if synonym_intent is not None:
            scores[synonym_intent] += 1.0
        exact_intents = {intent for ks, intent, _w in keywords if stemmed == ks}
        for keyword_stem, intent, weight in keywords:
            if stemmed == keyword_stem:
                scores[intent] += weight * 0.5
            elif intent not in exact_intents and len(stemmed) >= 5 and len(keyword_stem) >= 5:
                ratio = difflib.SequenceMatcher(None, stemmed, keyword_stem).ratio()
                if ratio >= 0.85:
                    scores[intent] += weight * ratio * 0.75
    return scores


def classify_intent(question: str) -> Intent:
    """Deterministic weighted intent classification for ``question``."""
    q = question.lower()
    scores: dict[Intent, float] = {intent: 0.0 for intent in INTENT_EVIDENCE}
    for intent, phrases in INTENT_EVIDENCE.items():
        for phrase, weight in phrases.items():
            if phrase in q:
                scores[intent] += weight
    if _PERCENT_RE.search(q):
        scores[Intent.SURGE_SIMULATION] += 1.5
    # Fuzzy layer always contributes: exact phrase hits keep their full
    # weight, while stemmed/edit-distance near-matches (misspellings and
    # paraphrases) add scaled evidence on top, so an incidental generic
    # keyword cannot outvote a misspelled content word.
    fuzzy = _fuzzy_scores(q)
    for intent, value in fuzzy.items():
        scores[intent] += value
    best_score = max(scores.values()) if scores else 0.0
    if best_score <= 0:
        return Intent.GENERAL_OVERVIEW
    for intent in _TIE_BREAK:
        if scores[intent] == best_score:
            return intent
    return Intent.GENERAL_OVERVIEW


