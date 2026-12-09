"""Facade over ``app.services.assistant`` (preserves historical imports).

New code should import from the focused submodules:
``assistant.intent``, ``assistant.entities``, ``assistant.context`` and
``assistant.engine``.
"""

import httpx  # noqa: F401  (re-exported: tests patch assistant_service.httpx.Client)

from app.services.assistant.context import _gather_context, supply_chain_action
from app.services.assistant.engine import (
    AssistantResult,
    _deterministic_answer,
    _gemini_answer_is_grounded,
    answer_assistant_query,
)
from app.services.assistant.entities import AssistantEntities, extract_entities
from app.services.assistant.intent import Intent, classify_intent

__all__ = [
    "AssistantEntities",
    "AssistantResult",
    "Intent",
    "_deterministic_answer",
    "_gather_context",
    "_gemini_answer_is_grounded",
    "answer_assistant_query",
    "classify_intent",
    "extract_entities",
    "httpx",
    "supply_chain_action",
]
