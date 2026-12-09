from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Optional


@dataclass
class IncomingStock:
    delivery_date: date
    quantity: int


@dataclass
class StockoutResult:
    usable_stock: int
    average_daily_demand: float
    days_of_stock: float
    reorder_point: float
    predicted_stockout_date: Optional[date]
    risk_level: str
    contributing_factors: str


def calculate_days_of_stock(usable_stock: int, average_daily_demand: float) -> float:
    if usable_stock <= 0:
        return 0.0
    if average_daily_demand <= 0:
        return 999.0
    return round(usable_stock / average_daily_demand, 2)


def calculate_reorder_point(
    average_daily_demand: float,
    lead_time_days: int,
    safety_stock: int,
) -> float:
    return round((max(0.0, average_daily_demand) * max(0, lead_time_days)) + max(0, safety_stock), 2)


def classify_stockout_risk(
    usable_stock: int,
    days_of_stock: float,
    reorder_point: float,
    safety_stock: int,
    lead_time_days: int,
    average_daily_demand: float,
    criticality: str = "Essential",
) -> str:
    """
    Documented deterministic risk classification rules:
    - Critical: usable_stock == 0, OR (demand > 0 and DOS <= 3.0 days), OR (demand > 0 and DOS < lead_time_days * 0.5)
    - High: demand > 0 and (DOS <= lead_time_days OR usable_stock <= safety_stock)
    - Medium: demand > 0 and (DOS <= lead_time_days + 7 OR usable_stock <= reorder_point)
    - Low: Otherwise (healthy stock above reorder point and > lead_time + 7 days)
    Note: For Critical medicines, threshold is tightened by 1 day on Critical/High boundaries.
    """
    if usable_stock <= 0:
        return "Critical"
    if average_daily_demand <= 0:
        return "Low"

    crit_bonus = 1.0 if criticality == "Critical" else 0.0
    if days_of_stock <= (3.0 + crit_bonus) or days_of_stock < max(1.0, lead_time_days * 0.5):
        return "Critical"
    if days_of_stock <= (lead_time_days + crit_bonus) or usable_stock <= safety_stock:
        return "High"
    if days_of_stock <= (lead_time_days + 7.0) or usable_stock <= reorder_point:
        return "Medium"
    return "Low"


def project_stockout_date(
    usable_stock: int,
    average_daily_demand: float,
    ref_date: date,
    incoming_orders: Optional[List[IncomingStock]] = None,
    horizon_days: int = 180,
) -> Optional[date]:
    if average_daily_demand <= 0:
        return None
    if usable_stock <= 0:
        return ref_date

    incoming_by_date: Dict[date, int] = {}
    for order in incoming_orders or []:
        if order.quantity > 0 and order.delivery_date >= ref_date:
            incoming_by_date[order.delivery_date] = (
                incoming_by_date.get(order.delivery_date, 0) + order.quantity
            )

    balance = float(usable_stock)
    # Same-day deliveries (arriving today) are available immediately.
    balance += incoming_by_date.pop(ref_date, 0)
    for day_offset in range(1, horizon_days + 1):
        current_day = ref_date + timedelta(days=day_offset)
        if current_day in incoming_by_date:
            balance += incoming_by_date[current_day]
        balance -= average_daily_demand
        if balance <= 0:
            return current_day
    return None


def evaluate_stockout(
    usable_stock: int,
    average_daily_demand: float,
    lead_time_days: int,
    safety_stock: int,
    ref_date: date,
    criticality: str = "Essential",
    incoming_orders: Optional[List[IncomingStock]] = None,
) -> StockoutResult:
    dos = calculate_days_of_stock(usable_stock, average_daily_demand)
    rop = calculate_reorder_point(average_daily_demand, lead_time_days, safety_stock)
    risk = classify_stockout_risk(
        usable_stock=usable_stock,
        days_of_stock=dos,
        reorder_point=rop,
        safety_stock=safety_stock,
        lead_time_days=lead_time_days,
        average_daily_demand=average_daily_demand,
        criticality=criticality,
    )
    stockout_date = project_stockout_date(
        usable_stock=usable_stock,
        average_daily_demand=average_daily_demand,
        ref_date=ref_date,
        incoming_orders=incoming_orders,
    )

    factors = []
    if usable_stock <= 0:
        factors.append("Zero usable inventory on hand")
    elif usable_stock <= safety_stock:
        factors.append(f"Usable stock ({usable_stock}) is at or below safety stock ({safety_stock})")
    elif usable_stock <= rop:
        factors.append(f"Usable stock ({usable_stock}) is below reorder point ({rop:.0f})")

    if average_daily_demand > 0 and dos <= lead_time_days:
        factors.append(f"Days of stock ({dos:.1f}d) is within supplier lead time ({lead_time_days}d)")
    if incoming_orders:
        total_in = sum(o.quantity for o in incoming_orders)
        factors.append(f"Confirmed incoming POs: +{total_in} units")
    if criticality == "Critical":
        factors.append("Medicine criticality: Critical")
    if not factors:
        factors.append(f"Healthy coverage ({dos:.1f} days of stock) above reorder point")

    return StockoutResult(
        usable_stock=usable_stock,
        average_daily_demand=round(average_daily_demand, 2),
        days_of_stock=dos,
        reorder_point=rop,
        predicted_stockout_date=stockout_date,
        risk_level=risk,
        contributing_factors="; ".join(factors),
    )
