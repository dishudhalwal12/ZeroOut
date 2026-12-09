"""What-if surge simulation comparing original vs simulated stockout metrics."""

from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session, joinedload

from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import evaluate_stockout
from app.models import Inventory, MedicineBatch, Prediction
from app.schemas import SimulationMetrics, SimulationRequest, SimulationResponse
from app.services._common import (
    _get_incoming_orders,
    get_average_lead_time,
    get_usable_stock,
    get_usable_stock_map,
)


def run_simulation(db: Session, req: SimulationRequest) -> Optional[SimulationResponse]:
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
    orig_demand = pred.predicted_daily_demand if pred else 2.0
    orig_usable = get_usable_stock(db, inv, ref_date)
    orig_safety = inv.medicine.minimum_safety_stock
    incoming = _get_incoming_orders(db, req.facility_id, req.medicine_id, ref_date)
    incoming_qty = sum(o.quantity for o in incoming)

    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    other_invs = (
        db.query(Inventory)
        .options(joinedload(Inventory.facility))
        .filter(Inventory.medicine_id == req.medicine_id, Inventory.facility_id != req.facility_id)
        .all()
    )
    other_usable_map = get_usable_stock_map(db, other_invs, ref_date)

    def build_metrics(
        usable: int,
        demand: float,
        lt: int,
        safety: int,
        exp_shift: int,
    ) -> SimulationMetrics:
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

        # Check network donors for this medicine
        best_donor_name = None
        best_surplus = 0
        for oi in other_invs:
            o_usable = other_usable_map.get(oi.id, 0)
            surplus = max(0, o_usable - inv.medicine.minimum_safety_stock - 10)
            if surplus > best_surplus:
                best_surplus = surplus
                best_donor_name = oi.facility.facility_name

        need = max(0, int(round(demand * 14)) + safety - usable)
        suggested_qty = min(best_surplus, need) if (so.risk_level in ("Critical", "High") and best_surplus > 0) else 0

        return SimulationMetrics(
            usable_stock=usable,
            daily_demand=round(demand, 2),
            days_of_stock=so.days_of_stock,
            predicted_stockout_date=so.predicted_stockout_date,
            risk_level=so.risk_level,
            reorder_point=so.reorder_point,
            recommended_procurement_qty=proc.recommended_quantity,
            redistribution_possible=suggested_qty > 0,
            suggested_transfer_qty=suggested_qty,
            suggested_donor_facility=best_donor_name if suggested_qty > 0 else None,
            expiring_within_30d_qty=exp_30_qty,
        )

    original = build_metrics(orig_usable, orig_demand, lead_time, orig_safety, 0)

    sim_usable = req.current_inventory_override if req.current_inventory_override is not None else orig_usable
    base_demand = req.daily_demand_override if req.daily_demand_override is not None else orig_demand
    sim_demand = max(0.1, round(base_demand * (1.0 + req.demand_multiplier_pct / 100.0), 2))
    sim_lt = req.lead_time_days_override if req.lead_time_days_override is not None else lead_time
    sim_safety = req.safety_stock_override if req.safety_stock_override is not None else orig_safety

    simulated = build_metrics(sim_usable, sim_demand, sim_lt, sim_safety, req.expiry_days_shift)

    delta_dos = round(simulated.days_of_stock - original.days_of_stock, 2)
    delta_proc = simulated.recommended_procurement_qty - original.recommended_procurement_qty

    summary = (
        f"Simulated scenario changes Days of Stock from {original.days_of_stock}d ({original.risk_level}) "
        f"to {simulated.days_of_stock}d ({simulated.risk_level}), a {delta_dos:+.1f} day shift. "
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
