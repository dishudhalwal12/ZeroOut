"""
FEFO expiry projection and deterministic wastage actions.

Pure functions (no DB/HTTP): batches are simulated in first-expiry-
first-out order against daily demand to compute quantity_at_risk,
then recommend_expiry_action maps (days_remaining, quantity_at_risk)
to a deterministic action plus rationale.
"""

from dataclasses import dataclass
from datetime import date
from typing import TypedDict


class BatchInput(TypedDict):
    """TypedDict batch row consumed by analyze_fefo_batches (id, batch_number, quantity, expiry_date)."""
    id: int
    batch_number: str
    quantity: int
    expiry_date: date


@dataclass
class BatchExpiryStatus:
    """
    FEFO projection result for one batch: days remaining, category, expected consumption, quantity at risk, action.
    """
    batch_id: int
    batch_number: str
    quantity: int
    expiry_date: date
    days_remaining: int
    expiry_category: str
    expected_consumed_before_expiry: int
    quantity_at_risk: int
    recommended_action: str
    action_rationale: str


ACTION_DISPOSE = "DISPOSE_EXPIRED"
ACTION_URGENT_REDISTRIBUTE = "URGENT_REDISTRIBUTE"
ACTION_PRIORITIZE_FEFO = "PRIORITIZE_FEFO_DISPENSE"
ACTION_REDUCE_REORDER = "REDUCE_REORDER_AND_MONITOR"
ACTION_SAFE_HOLD = "SAFE_HOLD"


def recommend_expiry_action(
    days_remaining: int,
    quantity: int,
    quantity_at_risk: int,
) -> tuple[str, str]:
    """Deterministic wastage-prevention action for one batch.

    The mapping is intentionally rule-based (no randomness, no model calls) so the
    recommendation is reproducible and auditable for every batch.
    """
    if quantity <= 0:
        return (
            ACTION_SAFE_HOLD,
            "No usable units remain in this batch; no wastage action is required.",
        )
    if days_remaining <= 0:
        return (
            ACTION_DISPOSE,
            f"Batch expired {abs(days_remaining)} day(s) ago. Quarantine and dispose of "
            f"{quantity} unit(s); it must never be dispensed or redistributed.",
        )
    if days_remaining <= 15:
        if quantity_at_risk > 0:
            return (
                ACTION_URGENT_REDISTRIBUTE,
                f"{quantity_at_risk} of {quantity} unit(s) will expire within {days_remaining} "
                "day(s). Candidate for inter-facility redistribution (subject to "
                "receiving-facility demand and transport constraints) to avoid wastage.",
            )
        return (
            ACTION_PRIORITIZE_FEFO,
            f"All {quantity} unit(s) are projected to be consumed within {days_remaining} "
            "day(s). Prioritize FEFO dispensing to maximize utilization before expiry.",
        )
    if days_remaining <= 45:
        if quantity_at_risk > 0:
            return (
                ACTION_PRIORITIZE_FEFO,
                f"{quantity_at_risk} of {quantity} unit(s) are at risk before expiry in "
                f"{days_remaining} day(s). Prioritise FEFO dispensing and offer surplus to "
                "network peers.",
            )
        return (
            ACTION_PRIORITIZE_FEFO,
            f"Batch is in the 16–45 day approaching-expiry window with {days_remaining} day(s) "
            "remaining; monitor demand and prioritize FEFO rotation.",
        )
    if quantity_at_risk > 0:
        return (
            ACTION_REDUCE_REORDER,
            f"{quantity_at_risk} of {quantity} unit(s) are projected to remain unused at expiry. "
            "Reduce the next reorder quantity and monitor consumption.",
        )
    return (
        ACTION_SAFE_HOLD,
        f"Coverage is healthy ({days_remaining} day(s) remaining, no projected wastage). "
        "No action required.",
    )


def classify_expiry_category(expiry_date: date, ref_date: date) -> str:
    """Bucket expiry_date vs ref_date: Expired (<=0d), Critical (<=15d), Approaching Expiry (<=45d), else Safe."""
    days_remaining = (expiry_date - ref_date).days
    if days_remaining <= 0:
        return "Expired"
    if days_remaining <= 15:
        return "Critical"
    if days_remaining <= 45:
        return "Approaching Expiry"
    return "Safe"


def analyze_fefo_batches(
    batches: list[BatchInput],
    daily_demand: float,
    ref_date: date,
) -> list[BatchExpiryStatus]:
    """
    Analyze batches using First Expiry, First Out (FEFO).
    Each batch dict must have: id, batch_number, quantity, expiry_date.
    Expired batches (days_remaining <= 0) have 0 expected consumption and full quantity_at_risk.
    """
    sorted_batches = sorted(batches, key=lambda b: b["expiry_date"])
    results: list[BatchExpiryStatus] = []
    cumulative_consumed = 0.0

    for b in sorted_batches:
        qty = int(b["quantity"])
        exp_date: date = b["expiry_date"]
        days_rem = (exp_date - ref_date).days
        category = classify_expiry_category(exp_date, ref_date)

        if days_rem <= 0 or qty <= 0:
            expected_consumed = 0
            at_risk = qty if days_rem <= 0 else 0
        else:
            total_possible_demand = max(0.0, daily_demand) * days_rem
            remaining_demand_for_batch = max(0.0, total_possible_demand - cumulative_consumed)
            expected_consumed = min(qty, int(round(remaining_demand_for_batch)))
            cumulative_consumed += expected_consumed
            at_risk = max(0, qty - expected_consumed)

        action, rationale = recommend_expiry_action(days_rem, qty, at_risk)

        results.append(
            BatchExpiryStatus(
                batch_id=b["id"],
                batch_number=b["batch_number"],
                quantity=qty,
                expiry_date=exp_date,
                days_remaining=days_rem,
                expiry_category=category,
                expected_consumed_before_expiry=expected_consumed,
                quantity_at_risk=at_risk,
                recommended_action=action,
                action_rationale=rationale,
            )
        )

    return results
