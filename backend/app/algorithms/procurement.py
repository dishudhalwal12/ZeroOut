from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional


@dataclass
class ProcurementPlan:
    recommended_quantity: int
    required_by_date: Optional[date]
    urgency: str
    estimated_cost: float
    explanation: str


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
    predicted_stockout_date: Optional[date] = None,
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
    recommended_qty = max(0, int(round(raw_qty)))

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
        f"With {usable_stock} usable, {confirmed_incoming_qty} incoming POs, and {planned_redistribution_in_qty} planned transfers, "
        f"procurement of {recommended_qty} units is needed (lead time {lead_time_days}d)."
    )

    return ProcurementPlan(
        recommended_quantity=recommended_qty,
        required_by_date=req_date,
        urgency=urgency,
        estimated_cost=estimated_cost,
        explanation=explanation,
    )
