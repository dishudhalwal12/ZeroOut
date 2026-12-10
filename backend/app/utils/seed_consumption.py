"""Deterministic consumption-history generation for the demo seed.

Split from ``app.utils.seed_catalog``: weekday cadence, holiday dips,
monsoon/outbreak windows, and a forward stock simulation that flags
stockout-censored days. Pure row building (no DB writes); the caller
in ``seed_catalog`` persists the returned rows.
"""

import math
import random
from datetime import date, timedelta

from app.models import ConsumptionHistory, Facility, Inventory, Medicine

# Last-mile demand dynamics for the consumption generator (deterministic):
# Mon..Sun clinic cadence, fixed-date holiday dips, and localized outbreak
# windows (facility ids are 1-based in creation order).
_WEEKDAY_FACTORS = (0.72, 1.18, 1.28, 1.15, 1.02, 0.62, 0.55)
_HOLIDAY_MD = {(1, 1), (1, 26), (8, 15), (10, 2), (12, 25)}
_OUTBREAK_WINDOWS = (
    (frozenset({3, 7, 11}), 120, 140, 1.6),
    (frozenset({5, 9}), 55, 72, 1.5),
)


def build_consumption_rows(
    inventories_map: dict[tuple[int, int], Inventory],
    facilities: list[Facility],
    medicines: list[Medicine],
    med_x: Medicine,
    med_y: Medicine,
    today: date,
    rng: random.Random,
) -> list[ConsumptionHistory]:
    # 6. Consumption History (180 days for core facility-medicine pairs, deterministic)
    """
    Generate deterministic consumption history for every inventory pair.

    Primary pairs get 180 days (others 45) with weekday cadence, seasonal/
    outbreak/holiday factors, and a forward stock simulation that flags
    stockout-censored days when dispensing is capped by zero stock.
    """
    consumption_rows: list[ConsumptionHistory] = []
    days_history = 180
    for (fac_id, med_id), inv in inventories_map.items():
        # Determine base daily demand
        if med_id == med_x.id and fac_id == facilities[0].id:
            base_demand = 2.0
        elif med_id == med_x.id and fac_id == facilities[1].id:
            base_demand = 5.0
        elif med_id == med_x.id and fac_id == facilities[2].id:
            base_demand = 3.0
        elif med_id == med_y.id and fac_id == facilities[0].id:
            base_demand = 3.0
        else:
            # Generate realistic daily demand relative to safety stock (1 to 18 units/day)
            med_obj = next(m for m in medicines if m.id == med_id)
            base_demand = max(1.5, round(med_obj.minimum_safety_stock / rng.uniform(4.0, 8.0), 1))

        # For primary demo facilities (A, B, C, D, E) and first 12 medicines, generate full 180-day series
        # For others, generate 45-day series to keep seed fast & compact
        num_days = days_history if (fac_id <= facilities[4].id and med_id <= medicines[11].id) else 45

        # Forward stock simulation for censoring: dispensed units are capped
        # by on-hand stock (replenished to current inventory level after a
        # zero-stock day), so capped days are flagged stockout_censored.
        stock_sim = inv.total_quantity
        for d_offset in range(num_days, 0, -1):
            c_date = today - timedelta(days=d_offset)
            censored = False
            # Keep exact deterministic mean for MED-X and MED-Y demo pairs
            if med_id in (med_x.id, med_y.id) and fac_id in (facilities[0].id, facilities[1].id, facilities[2].id):
                qty = int(round(base_demand))
            else:
                progress = (num_days - d_offset) / max(1, num_days)
                trend_slope = (((med_id * 3 + fac_id * 7) % 5) - 2) * 0.18
                trend_factor = 1.0 + trend_slope * progress
                weekday_factor = _WEEKDAY_FACTORS[c_date.weekday()]
                doy = c_date.timetuple().tm_yday
                seasonal_factor = (
                    1.0
                    + 0.22 * math.sin(2 * math.pi * doy / 365.0 + (med_id % 24) * (2 * math.pi / 24))
                    + 0.12 * math.sin(2 * math.pi * doy / 30.44 + fac_id)
                )
                # Periodic outbreak wave (~31d cycle, pair-specific phase):
                # learnable from lag/rolling momentum, realistic resurgences.
                wave_phase = ((med_id * 5 + fac_id * 11) % 31)
                wave = max(0.0, math.sin(2 * math.pi * ((num_days - d_offset + wave_phase) % 31) / 31.0))
                outbreak_factor = 1.0 + 0.35 * wave
                if med_obj.category in ("Respiratory", "Antibiotics") and c_date.month in (7, 8, 9):
                    outbreak_factor *= 1.35  # monsoon respiratory surge
                for fac_ids, lo, hi, factor in _OUTBREAK_WINDOWS:
                    if fac_id in fac_ids and lo <= d_offset <= hi:
                        outbreak_factor *= factor
                holiday_factor = 0.62 if (c_date.month, c_date.day) in _HOLIDAY_MD else 1.0
                noise = rng.uniform(0.86, 1.14)
                planned = max(
                    0,
                    int(
                        round(
                            base_demand
                            * trend_factor
                            * weekday_factor
                            * seasonal_factor
                            * outbreak_factor
                            * holiday_factor
                            * noise
                        )
                    ),
                )
                if stock_sim <= 0:
                    stock_sim += inv.total_quantity  # resupply arrived since yesterday
                if planned <= stock_sim:
                    qty = planned
                    stock_sim -= planned
                else:
                    qty = stock_sim
                    censored = True
                    stock_sim = 0

            consumption_rows.append(
                ConsumptionHistory(
                    facility_id=fac_id,
                    medicine_id=med_id,
                    consumption_date=c_date,
                    quantity_consumed=qty,
                    stockout_censored=censored,
                )
            )
    return consumption_rows
