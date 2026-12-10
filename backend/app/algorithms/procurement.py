"""
Procurement sizing and transparent multi-criteria supplier scoring.

Pure functions: calculate_procurement sizes an order from demand,
safety stock, confirmed incoming POs and planned transfers (MOQ/pack
aware); score_suppliers ranks active suppliers on lead time, price
and reliability/MOQ fit with normalized weights.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol


@dataclass
class ProcurementPlan:
    """Sized purchase recommendation: quantity, required-by date, urgency, estimated cost, explanation."""
    recommended_quantity: int
    required_by_date: date | None
    urgency: str
    estimated_cost: float
    explanation: str


def _apply_pack_and_moq(recommended_qty: int, min_order_quantity: int, pack_size: int) -> int:
    """Round a positive order up to pack multiples and the MOQ floor (0 stays 0)."""
    if recommended_qty <= 0:
        return recommended_qty
    pack = max(1, int(pack_size))
    if pack > 1:
        recommended_qty = int(math.ceil(recommended_qty / pack)) * pack
    moq = max(0, int(min_order_quantity))
    if recommended_qty < moq:
        recommended_qty = int(math.ceil(moq / pack)) * pack if pack > 1 else moq
    return recommended_qty


def calculate_procurement(
    usable_stock: int,
    daily_demand: float,
    safety_stock: int,
    lead_time_days: int,
    planning_period_days: int,
    confirmed_incoming_qty: int,
    planned_redistribution_in_qty: int,
    unit_price: float,
    ref_date: date,
    predicted_stockout_date: date | None = None,
    min_order_quantity: int = 0,
    pack_size: int = 1,
) -> ProcurementPlan:
    """
    Purchase Quantity = MAX(
        0,
        Expected Demand During Planning Period + Safety Stock
        - Available Usable Stock - Confirmed Incoming Stock - Planned Redistribution
    )
    """
    expected_demand = max(0.0, daily_demand) * max(1, planning_period_days)
    raw_qty = (
        expected_demand
        + max(0, safety_stock)
        - max(0, usable_stock)
        - max(0, confirmed_incoming_qty)
        - max(0, planned_redistribution_in_qty)
    )
    recommended_qty = _apply_pack_and_moq(max(0, int(round(raw_qty))), min_order_quantity, pack_size)

    if recommended_qty <= 0:
        return ProcurementPlan(
            recommended_quantity=0,
            required_by_date=None,
            urgency="none",
            estimated_cost=0.0,
            explanation="Sufficient usable stock and incoming supply to cover planning period and safety stock.",
        )

    dos = (usable_stock / daily_demand) if daily_demand > 0 else None
    if usable_stock == 0 or (dos is not None and dos <= lead_time_days):
        urgency = "critical"
    elif dos is not None and dos <= lead_time_days + 7:
        urgency = "high"
    else:
        urgency = "medium"

    if predicted_stockout_date is not None:
        req_date = max(ref_date, predicted_stockout_date - timedelta(days=lead_time_days))
    else:
        req_date = ref_date

    estimated_cost = round(recommended_qty * max(0.0, unit_price), 2)
    explanation = (
        f"Expected {planning_period_days}-day demand is {expected_demand:.0f} units + {safety_stock} safety stock. "
        f"With {usable_stock} usable, {confirmed_incoming_qty} incoming POs, "
        f"and {planned_redistribution_in_qty} planned transfers, "
        f"procurement of {recommended_qty} units is needed (lead time {lead_time_days}d)."
    )

    return ProcurementPlan(
        recommended_quantity=recommended_qty,
        required_by_date=req_date,
        urgency=urgency,
        estimated_cost=estimated_cost,
        explanation=explanation,
    )


class SupplierCriteria(Protocol):
    """Fields supplier scoring needs (the Supplier ORM model satisfies it)."""

    id: int
    supplier_name: str
    average_lead_time_days: int
    price_factor: float
    reliability_score: int
    min_order_quantity: int
    is_active: bool


@dataclass
class SupplierScore:
    """One supplier's normalized lead/price/reliability components and weighted total score."""
    supplier_id: int
    supplier_name: str
    score: float
    lead_time_days: int
    price_factor: float
    reliability_score: int
    min_order_quantity: int
    lead_component: float
    price_component: float
    reliability_component: float
    moq_fit: float


# Transparent multi-criteria weights: lead time, price, reliability/MOQ fit.
DEFAULT_SUPPLIER_WEIGHTS: tuple[float, float, float] = (0.45, 0.30, 0.25)


def score_suppliers(
    suppliers: Sequence[SupplierCriteria],
    quantity: int,
    weights: tuple[float, float, float] = DEFAULT_SUPPLIER_WEIGHTS,
) -> list[SupplierScore]:
    """Rank active suppliers by a transparent weighted score (descending).

    Lead time and price factor are min-max normalized across the candidate
    set (lower is better -> component 1.0); reliability is score/100; MOQ
    fit is min(1, quantity/MOQ). The reliability/MOQ component averages
    reliability and MOQ fit. Weights are normalized to sum to 1, so any
    non-negative sensitivity weights can be passed. Ties break by id ASC.
    """
    candidates = [s for s in suppliers if s.is_active]
    if not candidates:
        return []
    total_weight = sum(weights)
    if total_weight <= 0:
        raise ValueError("supplier scoring weights must sum to a positive value")
    w_lead, w_price, w_rel = (w / total_weight for w in weights)
    leads = [s.average_lead_time_days for s in candidates]
    prices = [s.price_factor for s in candidates]
    lead_span = max(leads) - min(leads)
    price_span = max(prices) - min(prices)
    scores: list[SupplierScore] = []
    for s in candidates:
        lead_component = 1.0 if lead_span == 0 else 1.0 - (s.average_lead_time_days - min(leads)) / lead_span
        price_component = 1.0 if price_span == 0 else 1.0 - (s.price_factor - min(prices)) / price_span
        reliability_component = max(0.0, min(1.0, s.reliability_score / 100.0))
        moq_fit = 1.0 if s.min_order_quantity <= 0 else min(1.0, max(0, quantity) / s.min_order_quantity)
        rel_moq_component = 0.5 * reliability_component + 0.5 * moq_fit
        score = w_lead * lead_component + w_price * price_component + w_rel * rel_moq_component
        scores.append(
            SupplierScore(
                supplier_id=s.id,
                supplier_name=s.supplier_name,
                score=round(score, 6),
                lead_time_days=s.average_lead_time_days,
                price_factor=s.price_factor,
                reliability_score=s.reliability_score,
                min_order_quantity=s.min_order_quantity,
                lead_component=round(lead_component, 6),
                price_component=round(price_component, 6),
                reliability_component=round(rel_moq_component, 6),
                moq_fit=round(moq_fit, 6),
            )
        )
    scores.sort(key=lambda sc: (-sc.score, sc.supplier_id))
    return scores


def supplier_rationale(score: SupplierScore) -> str:
    """One-line human-readable rationale stored/returned with the selection."""
    return (
        f"[supplier: {score.supplier_name} score={score.score:.3f} "
        f"(lead {score.lead_time_days}d component={score.lead_component:.2f}, "
        f"price factor={score.price_factor:.2f} component={score.price_component:.2f}, "
        f"reliability={score.reliability_score}/100, MOQ={score.min_order_quantity} "
        f"fit={score.moq_fit:.2f})]"
    )
