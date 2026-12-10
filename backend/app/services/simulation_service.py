"""What-if surge simulation comparing original vs simulated stockout metrics."""

from datetime import date, timedelta

from sqlalchemy.orm import Session, joinedload

from app.algorithms.optimization import estimate_transport_days, haversine_km
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import evaluate_stockout
from app.models import Inventory, MedicineBatch, Prediction
from app.schemas import SimulationMetrics, SimulationRequest, SimulationResponse
from app.services._common import (
    get_average_lead_time,
    get_incoming_orders,
    get_usable_stock,
    get_usable_stock_map,
    history_demand_map,
)


def run_simulation(db: Session, req: SimulationRequest) -> SimulationResponse | None:
    """
    What-if demand/stock/lead-time scenario for one facility-medicine pair.

    Returns None when no inventory row matches; otherwise baseline vs
    simulated DOS, risk, and procurement deltas with no database writes.
    """
    ref_date = date.today()
    inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == req.facility_id,
            Inventory.medicine_id == req.medicine_id,
        )
        .first()
    )
    if not inv:
        return None

    lead_time = get_average_lead_time(db)
    pred = (
        db.query(Prediction)
        .filter(
            Prediction.facility_id == req.facility_id,
            Prediction.medicine_id == req.medicine_id,
        )
        .first()
    )
    history_demand = history_demand_map(db, ref_date)
    if pred is not None:
        orig_demand = pred.predicted_daily_demand
        orig_demand_source = "prediction"
    elif (req.facility_id, req.medicine_id) in history_demand:
        orig_demand = history_demand[(req.facility_id, req.medicine_id)]
        orig_demand_source = "consumption_history"
    else:
        orig_demand = 0.0
        orig_demand_source = "default_fallback"
    orig_usable = get_usable_stock(db, inv, ref_date)
    orig_safety = inv.medicine.minimum_safety_stock
    incoming = get_incoming_orders(db, req.facility_id, req.medicine_id, ref_date)
    incoming_qty = sum(o.quantity for o in incoming)

    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    other_invs = (
        db.query(Inventory)
        .options(joinedload(Inventory.facility))
        .filter(Inventory.medicine_id == req.medicine_id, Inventory.facility_id != req.facility_id)
        .order_by(Inventory.facility_id.asc())
        .limit(10_000)
        .all()
    )
    other_usable_map = get_usable_stock_map(db, other_invs, ref_date)
    donor_batches_by_inv: dict[int, list[MedicineBatch]] = {}
    if other_invs:
        for b in (
            db.query(MedicineBatch)
            .filter(MedicineBatch.inventory_id.in_([oi.id for oi in other_invs]))
            .order_by(MedicineBatch.expiry_date.asc())
            .limit(10_000)
            .all()
        ):
            donor_batches_by_inv.setdefault(b.inventory_id, []).append(b)
    donor_pred_map = {
        (p_.facility_id, p_.medicine_id): p_
        for p_ in db.query(Prediction)
        .filter(Prediction.medicine_id == req.medicine_id)
        .limit(10_000)
        .all()
    }

    def build_metrics(
        usable: int,
        demand: float,
        lt: int,
        safety: int,
        exp_shift: int,
        demand_source: str = "prediction",
    ) -> SimulationMetrics:
        """Compute DOS/risk/stockout metrics for one demand/lead-time scenario."""
        so = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=demand,
            lead_time_days=lt,
            safety_stock=safety,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
        )
        proc = calculate_procurement(
            usable_stock=usable,
            daily_demand=demand,
            safety_stock=safety,
            lead_time_days=lt,
            planning_period_days=30,
            confirmed_incoming_qty=incoming_qty,
            planned_redistribution_in_qty=0,
            unit_price=inv.medicine.unit_price,
            ref_date=ref_date,
            predicted_stockout_date=so.predicted_stockout_date,
        )
        exp_30_qty = sum(
            b.quantity
            for b in batches
            if 0 < ((b.expiry_date + timedelta(days=exp_shift)) - ref_date).days <= 30
        )

        # Real donor eligibility (mirrors the redistribution solver rules):
        # surplus above safety + 7 days of the donor's own demand, batches
        # surviving transit + 7 days, storage matching the medicine.
        best_donor_name = None
        best_surplus = 0
        for oi in other_invs:
            o_usable = other_usable_map.get(oi.id, 0)
            donor_pred = donor_pred_map.get((oi.facility_id, req.medicine_id))
            donor_demand = (
                donor_pred.predicted_daily_demand
                if donor_pred is not None
                else history_demand.get((oi.facility_id, req.medicine_id), 0.0)
            )
            reserve_buffer = inv.medicine.minimum_safety_stock + int(round(donor_demand * 7))
            surplus = max(0, o_usable - reserve_buffer)
            if surplus <= 0:
                continue
            dist_km = haversine_km(
                oi.facility.latitude, oi.facility.longitude,
                inv.facility.latitude, inv.facility.longitude,
            )
            transit_days = estimate_transport_days(dist_km)
            eligible_qty = 0
            for b in donor_batches_by_inv.get(oi.id, []):
                if b.storage_requirements != inv.medicine.storage_requirements:
                    continue
                if (b.expiry_date - ref_date).days <= transit_days + 7:
                    continue
                eligible_qty += b.quantity
            eligible = min(surplus, eligible_qty)
            if eligible > best_surplus:
                best_surplus = eligible
                best_donor_name = oi.facility.facility_name

        need = max(0, int(round(demand * 14)) + safety - usable)
        suggested_qty = min(best_surplus, need) if (so.risk_level in ("Critical", "High") and best_surplus > 0) else 0

        return SimulationMetrics(
            usable_stock=usable,
            daily_demand=round(demand, 2),
            days_of_stock=so.days_of_stock,
            demand_source=demand_source,
            predicted_stockout_date=so.predicted_stockout_date,
            risk_level=so.risk_level,
            reorder_point=so.reorder_point,
            recommended_procurement_qty=proc.recommended_quantity,
            redistribution_possible=suggested_qty > 0,
            suggested_transfer_qty=suggested_qty,
            suggested_donor_facility=best_donor_name if suggested_qty > 0 else None,
            expiring_within_30d_qty=exp_30_qty,
        )

    original = build_metrics(orig_usable, orig_demand, lead_time, orig_safety, 0, orig_demand_source)

    sim_usable = req.current_inventory_override if req.current_inventory_override is not None else orig_usable
    base_demand = req.daily_demand_override if req.daily_demand_override is not None else orig_demand
    sim_demand = max(0.1, round(base_demand * (1.0 + req.demand_multiplier_pct / 100.0), 2))
    sim_lt = req.lead_time_days_override if req.lead_time_days_override is not None else lead_time
    sim_safety = req.safety_stock_override if req.safety_stock_override is not None else orig_safety

    sim_source = "override" if req.daily_demand_override is not None else orig_demand_source
    simulated = build_metrics(sim_usable, sim_demand, sim_lt, sim_safety, req.expiry_days_shift, sim_source)

    if simulated.days_of_stock is None or original.days_of_stock is None:
        delta_dos = None
    else:
        delta_dos = round(simulated.days_of_stock - original.days_of_stock, 2)
    delta_proc = simulated.recommended_procurement_qty - original.recommended_procurement_qty

    def _fmt_dos(value: float | None) -> str:
        """Format days-of-stock for display: value with 1dp, or 'N/A' when unbounded/unknown."""
        return f"{value}d" if value is not None else "unbounded (no demand)"

    delta_text = f"{delta_dos:+.1f} day shift" if delta_dos is not None else "unbounded-coverage change"
    summary = (
        f"Simulated scenario changes Days of Stock from {_fmt_dos(original.days_of_stock)} ({original.risk_level}) "
        f"to {_fmt_dos(simulated.days_of_stock)} ({simulated.risk_level}), a {delta_text}. "
        f"30-day procurement requirement changes by {delta_proc:+d} units."
    )

    return SimulationResponse(
        facility_id=inv.facility_id,
        facility_name=inv.facility.facility_name,
        medicine_id=inv.medicine_id,
        medicine_name=inv.medicine.medicine_name,
        original=original,
        simulated=simulated,
        delta_days_of_stock=delta_dos,
        delta_procurement_qty=delta_proc,
        summary=summary,
    )
