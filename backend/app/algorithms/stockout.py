"""
Days-of-stock, reorder point, risk tiers, and stockout projection.

Pure deterministic rules shared by predictions, the assistant surge
projection, and simulations. evaluate_stockout is the single entry
point and also propagates the ML uncertainty band into DOS/date ranges.
"""

from dataclasses import dataclass
from datetime import date, timedelta

# Risk-tier thresholds (days of stock) and the daily-balance walk horizon.
CRITICAL_DOS_DAYS = 3.0
HIGH_RISK_LEAD_MULTIPLIER = 0.5
MEDIUM_RISK_BUFFER_DAYS = 7.0
MAX_FORECAST_HORIZON_DAYS = 180


@dataclass
class IncomingStock:
    """One confirmed inbound delivery (date + quantity) credited by project_stockout_date."""
    delivery_date: date
    quantity: int


@dataclass
class StockoutResult:
    """
    Full stockout evaluation: DOS point/range, reorder point, risk tier, contributing factors, stockout date range.
    """
    usable_stock: int
    average_daily_demand: float
    days_of_stock: float | None
    reorder_point: float
    predicted_stockout_date: date | None
    risk_level: str
    contributing_factors: str
    demand_low: float = 0.0
    demand_high: float = 0.0
    dos_low: float | None = None
    dos_high: float | None = None
    stockout_date_earliest: date | None = None
    stockout_date_latest: date | None = None


def calculate_days_of_stock(usable_stock: int, average_daily_demand: float) -> float | None:
    """Days of stock, or None when demand is zero (unbounded coverage)."""
    if usable_stock <= 0:
        return 0.0
    if average_daily_demand <= 0:
        return None
    return round(usable_stock / average_daily_demand, 2)


def calculate_reorder_point(
    average_daily_demand: float,
    lead_time_days: int,
    safety_stock: int,
) -> float:
    """ROP = max(0, daily_demand) * max(0, lead_time_days) + max(0, safety_stock), rounded to 2dp."""
    return round((max(0.0, average_daily_demand) * max(0, lead_time_days)) + max(0, safety_stock), 2)


def classify_stockout_risk(
    usable_stock: int,
    days_of_stock: float | None,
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
    if average_daily_demand <= 0 or days_of_stock is None:
        return "Low"

    crit_bonus = 1.0 if criticality == "Critical" else 0.0
    if (
        days_of_stock <= (CRITICAL_DOS_DAYS + crit_bonus)
        or days_of_stock < max(1.0, lead_time_days * HIGH_RISK_LEAD_MULTIPLIER)
    ):
        return "Critical"
    if days_of_stock <= (lead_time_days + crit_bonus) or usable_stock <= safety_stock:
        return "High"
    if days_of_stock <= (lead_time_days + MEDIUM_RISK_BUFFER_DAYS) or usable_stock <= reorder_point:
        return "Medium"
    return "Low"


def project_stockout_date(
    usable_stock: int,
    average_daily_demand: float,
    ref_date: date,
    incoming_orders: list[IncomingStock] | None = None,
    horizon_days: int = MAX_FORECAST_HORIZON_DAYS,
) -> date | None:
    """
    First date the daily balance reaches zero within horizon_days (default 180).

    Same-day deliveries credit immediately; later deliveries credit on their
    date before that day's demand is subtracted. Returns None when demand
    is not positive or stock survives the horizon; ref_date when already empty.
    """
    if average_daily_demand <= 0:
        return None
    if usable_stock <= 0:
        return ref_date

    incoming_by_date: dict[date, int] = {}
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


def _effective_demand_band(
    average_daily_demand: float, demand_low: float | None, demand_high: float | None
) -> tuple[float, float]:
    """Floor/swap the ML uncertainty band so low <= high and both are >= 0."""
    eff_low = max(0.0, demand_low) if demand_low is not None else max(0.0, average_daily_demand)
    eff_high = max(eff_low, demand_high) if demand_high is not None else max(0.0, average_daily_demand)
    if eff_high < eff_low:  # inverted band input: swap so low/high stay ordered
        eff_low, eff_high = eff_high, eff_low
    return eff_low, eff_high


def _build_contributing_factors(
    usable_stock: int,
    safety_stock: int,
    reorder_point: float,
    average_daily_demand: float,
    days_of_stock: float | None,
    lead_time_days: int,
    incoming_orders: list[IncomingStock] | None,
    eff_low: float,
    eff_high: float,
    dos_low: float | None,
    dos_high: float | None,
    criticality: str,
) -> str:
    """Human-readable root-cause factors for the risk tier (see classify_stockout_risk)."""
    factors = []
    if usable_stock <= 0:
        factors.append("Zero usable inventory on hand")
    elif usable_stock <= safety_stock:
        factors.append(f"Usable stock ({usable_stock}) is at or below safety stock ({safety_stock})")
    elif usable_stock <= reorder_point:
        factors.append(f"Usable stock ({usable_stock}) is below reorder point ({reorder_point:.0f})")
    if average_daily_demand > 0 and days_of_stock is not None and days_of_stock <= lead_time_days:
        factors.append(f"Days of stock ({days_of_stock:.1f}d) is within supplier lead time ({lead_time_days}d)")
    if incoming_orders:
        total_in = sum(o.quantity for o in incoming_orders)
        factors.append(f"Confirmed incoming POs: +{total_in} units")
    if eff_high > eff_low and dos_low is not None and dos_high is not None:
        factors.append(
            f"Uncertainty band: demand {eff_low:.2f}-{eff_high:.2f}/day, DOS {dos_low:.1f}-{dos_high:.1f} days"
        )
    if criticality == "Critical":
        factors.append("Medicine criticality: Critical")
    if not factors:
        dos_label = f"{days_of_stock:.1f} days" if days_of_stock is not None else "unbounded (no demand)"
        factors.append(f"Healthy coverage ({dos_label} of stock) above reorder point")
    return "; ".join(factors)


def evaluate_stockout(
    usable_stock: int,
    average_daily_demand: float,
    lead_time_days: int,
    safety_stock: int,
    ref_date: date,
    criticality: str = "Essential",
    incoming_orders: list[IncomingStock] | None = None,
    demand_low: float | None = None,
    demand_high: float | None = None,
) -> StockoutResult:
    """
    Combine DOS, ROP, risk tier, stockout projection, and human-readable factors.

    demand_low/demand_high (ML uncertainty band) propagate pessimistically
    (high demand -> earliest date/lowest DOS) and optimistically (low demand
    -> latest date/highest DOS). Inputs are floored at zero so inverted or
    negative bands cannot produce negative coverage.
    """
    # Uncertainty propagation: demand_high (pessimistic) -> earliest stockout
    # and lowest DOS; demand_low (optimistic) -> latest stockout / highest DOS.
    eff_low, eff_high = _effective_demand_band(average_daily_demand, demand_low, demand_high)
    dos = calculate_days_of_stock(usable_stock, average_daily_demand)
    dos_low = calculate_days_of_stock(usable_stock, eff_high)
    dos_high = calculate_days_of_stock(usable_stock, eff_low)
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
    earliest = project_stockout_date(
        usable_stock=usable_stock,
        average_daily_demand=eff_high,
        ref_date=ref_date,
        incoming_orders=incoming_orders,
    )
    latest = project_stockout_date(
        usable_stock=usable_stock,
        average_daily_demand=eff_low,
        ref_date=ref_date,
        incoming_orders=incoming_orders,
    )
    return StockoutResult(
        usable_stock=usable_stock,
        average_daily_demand=round(average_daily_demand, 2),
        days_of_stock=dos,
        reorder_point=rop,
        predicted_stockout_date=stockout_date,
        risk_level=risk,
        contributing_factors=_build_contributing_factors(
            usable_stock, safety_stock, rop, average_daily_demand, dos, lead_time_days,
            incoming_orders, eff_low, eff_high, dos_low, dos_high, criticality,
        ),
        demand_low=round(eff_low, 2),
        demand_high=round(eff_high, 2),
        dos_low=dos_low,
        dos_high=dos_high,
        stockout_date_earliest=earliest,
        stockout_date_latest=latest,
    )
