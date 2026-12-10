"""Structured Intent classifier + entity extraction + typed grounding proofs."""

import pytest

from app.schemas.assistant import AssistantContext
from app.services.assistant.engine import _gemini_answer_is_grounded
from app.services.assistant.entities import extract_entities
from app.services.assistant.intent import Intent, classify_intent

PARAPHRASES = [
    # stockout_risk
    ("Which medicines will run out soon?", Intent.STOCKOUT_RISK),
    ("Any critical shortage at Facility A?", Intent.STOCKOUT_RISK),
    ("What is the stockout situation?", Intent.STOCKOUT_RISK),
    ("Low stock warnings anywhere?", Intent.STOCKOUT_RISK),
    # expiry
    ("Which medicines are approaching expiry?", Intent.EXPIRY),
    ("Show batches near expiry", Intent.EXPIRY),
    ("Any expired stock we must dispose of?", Intent.EXPIRY),
    ("What wastage risk comes from shelf life?", Intent.EXPIRY),
    # redistribution
    ("Which facilities have transferable surplus?", Intent.REDISTRIBUTION),
    ("Can we transfer stock from a donor facility?", Intent.REDISTRIBUTION),
    ("How do we redistribute surplus medicines?", Intent.REDISTRIBUTION),
    ("Move stock to the shortage facility", Intent.REDISTRIBUTION),
    # procurement
    ("What should we purchase this month?", Intent.PROCUREMENT),
    ("Do we need to order more medicine?", Intent.PROCUREMENT),
    ("Procurement recommendations please", Intent.PROCUREMENT),
    ("Which supplier orders are needed?", Intent.PROCUREMENT),
    # surge_simulation
    ("What happens if consumption increases by 30%?", Intent.SURGE_SIMULATION),
    ("Simulate a 50% demand surge", Intent.SURGE_SIMULATION),
    ("What if demand doubles?", Intent.SURGE_SIMULATION),
    ("Model a scenario where usage rises 20%", Intent.SURGE_SIMULATION),
    # general_overview
    ("Give me a network overview", Intent.GENERAL_OVERVIEW),
    ("Summarize the current situation", Intent.GENERAL_OVERVIEW),
    ("Overall status report please", Intent.GENERAL_OVERVIEW),
    ("Hello, how are things today?", Intent.GENERAL_OVERVIEW),
]


@pytest.mark.parametrize("question,expected", PARAPHRASES)
def test_intent_classifier_paraphrases(question, expected):
    assert classify_intent(question) is expected


def _ctx() -> AssistantContext:
    return AssistantContext.model_validate(
        {
            "critical_shortages": [
                {
                    "facility": 1,
                    "facility_name": "Facility A - Apex Metro Medical Center",
                    "medicine_name": "Medicine X (Ceftriaxone 1g Inj)",
                    "daily_demand": 2.0,
                    "days_of_stock": 2.5,
                    "risk_level": "Critical",
                    "stockout_date": "2026-12-12",
                    "contributing_factors": "Low stock",
                    "recommended_action": "Redistribute.",
                    "usable_stock": 5,
                    "incoming_orders": [{"delivery_date": "2026-12-15", "quantity": 40}],
                }
            ],
            "affected_facilities": ["Facility A - Apex Metro Medical Center"],
            "expiring_batches": [],
            "pending_redistributions": [],
            "pending_procurements": [],
        }
    )


def test_entity_extraction_matches_live_context_records():
    ctx = _ctx()
    entities = extract_entities(
        "What happens to Medicine X (Ceftriaxone 1g Inj) at Facility A - Apex Metro "
        "Medical Center if demand rises 40%?",
        ctx,
    )
    assert entities.medicine_name == "Medicine X (Ceftriaxone 1g Inj)"
    assert entities.facility_name == "Facility A - Apex Metro Medical Center"
    assert entities.surge_percent == 40.0


def test_entity_extraction_no_match_returns_none():
    entities = extract_entities("Give me a network overview", _ctx())
    assert entities.facility_name is None
    assert entities.medicine_name is None
    assert entities.surge_percent is None


def test_typed_grounding_accepts_context_numbers():
    ctx = _ctx()
    assert _gemini_answer_is_grounded("Only 5 units with 2.5 days of stock at 2.0/day.", ctx, "status?")
    # Percentages from the question itself are allowed.
    assert _gemini_answer_is_grounded("A 40% rise would hurt.", ctx, "what if +40%?") is True


def test_typed_grounding_rejects_dates_ids_and_invented_numbers():
    ctx = _ctx()
    # 2026 comes only from a date string in context -> not a typed numeric field.
    assert _gemini_answer_is_grounded("Stockout on 2026-12-12.", ctx, "status?") is False
    assert _gemini_answer_is_grounded("Transfer 999 units now.", ctx, "status?") is False
    assert _gemini_answer_is_grounded("", ctx, "status?") is False
    assert _gemini_answer_is_grounded("   ", ctx, "status?") is False


def test_grounding_rejects_fabricated_facility_name():
    ctx = _ctx()
    assert _gemini_answer_is_grounded("Facility A has 5 units.", ctx, "status?") is True
    assert _gemini_answer_is_grounded("Facility Z has 5 units.", ctx, "status?") is False


def test_grounding_rejects_fabricated_medicine_name():
    ctx = _ctx()
    assert _gemini_answer_is_grounded("Medicine X has 5 units.", ctx, "status?") is True
    assert _gemini_answer_is_grounded("Medicine Q has 5 units.", ctx, "status?") is False


FUZZY_CASES = [
    ("which meds are facing a stokout soon?", Intent.STOCKOUT_RISK),
    ("any expriry tipe risks in the network?", Intent.EXPIRY),
    ("how to redistibute surplus stock?", Intent.REDISTRIBUTION),
    ("we are runing low on medicines", Intent.STOCKOUT_RISK),
    ("medicinces are outofstock at clinics", Intent.STOCKOUT_RISK),
    ("what will wastage from expiring batches look like?", Intent.EXPIRY),
    ("can we shift surplus to the short facilities?", Intent.REDISTRIBUTION),
    ("how do we restock insulin urgently?", Intent.PROCUREMENT),
    ("hypothetical: what if demand doubles?", Intent.SURGE_SIMULATION),
    ("procuremnt plan for next month", Intent.PROCUREMENT),
    ("supplies are depleting fast", Intent.STOCKOUT_RISK),
    ("balance stock across facilities", Intent.REDISTRIBUTION),
]


@pytest.mark.parametrize("question,expected", FUZZY_CASES)
def test_intent_classifier_fuzzy_typos_and_paraphrases(question, expected):
    assert classify_intent(question) is expected
