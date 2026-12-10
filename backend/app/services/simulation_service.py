"""What-if surge simulation comparing original vs simulated stockout metrics."""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session, joinedload

from app.algorithms.optimization import estimate_transport_days, haversine_km
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.models import Inventory, MedicineBatch, Prediction
from app.schemas import SimulationMetrics, SimulationRequest, SimulationResponse
from app.services._common import (
    get_average_lead_time,
    get_incoming_orders,
    get_usable_stock,
    get_usable_stock_map,
    history_demand_map,
)

# Bounded donor scan: far above the seeded network while keeping queries finite.
MAX_DONOR_INVENTORIES = 10_000
# Procurement horizon used for the simulated order suggestion.
SIMULATION_PLANNING_PERIOD_DAYS = 30
# Donor must retain this many days of its own demand above safety stock.
DONOR_RESERVE_DAYS = 7
# Demand cover window used to size a suggested redistribution.
SUGGESTED_TRANSFER_COVER_DAYS = 14


@dataclass(frozen=True)
class _SimulationInputs:
    """DB state a what-if scenario is evaluated against (loaded once)."""

    ref_date: date
    inv: Inventory
    lead_time: int
    orig_demand: float
    orig_demand_source: str
    orig_usable: int
    orig_safety: int
    incoming: list[IncomingStock]
    incoming_qty: int
    batches: list[MedicineBatch]
    other_invs: list[Inventory]
    other_usable_map: dict[int, int]
    donor_batches_by_inv: dict[int, list[MedicineBatch]]
    donor_pred_map: dict[tuple[int, int], Prediction]
    history_demand: dict[tuple[int, int], float]


def _load_donor_candidates(
    db: Session, req: SimulationRequest, ref_date: date
) -> tuple[list[Inventory], dict[int, int], dict[int, list[MedicineBatch]], dict[tuple[int, int], Prediction]]:
    """Other facilities' inventories/batches/predictions for the same medicine."""
    other_invs = (
        db.query(Inventory)
        .options(joinedload(Inventory.facility))
        .filter(Inventory.medicine_id == req.medicine_id, Inventory.facility_id != req.facility_id)
        .order_by(Inventory.facility_id.asc())
        .limit(MAX_DONOR_INVENTORIES)
        .all()
    )
    donor_batches_by_inv: dict[int, list[MedicineBatch]] = {}
    if other_invs:
        for b in (
            db.query(MedicineBatch)
            .filter(MedicineBatch.inventory_id.in_([oi.id for oi in other_invs]))
            .order_by(MedicineBatch.expiry_date.asc())
            .limit(MAX_DONOR_INVENTORIES)
            .all()
        ):
            donor_batches_by_inv.setdefault(b.inventory_id, []).append(b)
    donor_pred_map = {
        (p_.facility_id, p_.medicine_id): p_
        for p_ in db.query(Prediction)
        .filter(Prediction.medicine_id == req.medicine_id)
        .limit(MAX_DONOR_INVENTORIES)
        .all()
    }
    usable = get_usable_stock_map(db, other_invs, ref_date)
    return other_invs, usable, donor_batches_by_inv, donor_pred_map


def _load_simulation_inputs(db: Session, req: SimulationRequest) -> _SimulationInputs | None:
    """Load the target pair, its demand baseline, stock, and donor candidates.

    Returns None when no inventory row matches the requested pair.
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
    incoming = get_incoming_orders(db, req.facility_id, req.medicine_id, ref_date)

    other_invs, other_usable_map, donor_batches_by_inv, donor_pred_map = _load_donor_candidates(db, req, ref_date)
    return _SimulationInputs(
        ref_date=ref_date,
        inv=inv,
        lead_time=lead_time,
        orig_demand=orig_demand,
        orig_demand_source=orig_demand_source,
        orig_usable=get_usable_stock(db, inv, ref_date),
        orig_safety=inv.medicine.minimum_safety_stock,
        incoming=incoming,
        incoming_qty=sum(o.quantity for o in incoming),
        batches=db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all(),
        other_invs=other_invs,
        other_usable_map=other_usable_map,
        donor_batches_by_inv=donor_batches_by_inv,
        donor_pred_map=donor_pred_map,
        history_demand=history_demand,
    )


def _find_best_donor(inputs: _SimulationInputs) -> tuple[str | None, int]:
    """Best eligible donor under the redistribution solver rules.

    Surplus is measured above safety stock plus DONOR_RESERVE_DAYS of the
    donor's own demand; only batches surviving transit + buffer with
    matching storage count. Returns (facility_name, eligible_qty) or
    (None, 0) when no donor qualifies.
    """
    inv = inputs.inv
    best_donor_name: str | None = None
    best_surplus = 0
    for oi in inputs.other_invs:
        o_usable = inputs.other_usable_map.get(oi.id, 0)
        donor_pred = inputs.donor_pred_map.get((oi.facility_id, inv.medicine_id))
        donor_demand = (
            donor_pred.predicted_daily_demand
            if donor_pred is not None
            else inputs.history_demand.get((oi.facility_id, inv.medicine_id), 0.0)
        )
        reserve_buffer = inv.medicine.minimum_safety_stock + int(round(donor_demand * DONOR_RESERVE_DAYS))
        surplus = max(0, o_usable - reserve_buffer)
        if surplus <= 0:
            continue
        dist_km = haversine_km(
            oi.facility.latitude, oi.facility.longitude,
            inv.facility.latitude, inv.facility.longitude,
        )
        transit_days = estimate_transport_days(dist_km)
        eligible_qty = 0
        for b in inputs.donor_batches_by_inv.get(oi.id, []):
            if b.storage_requirements != inv.medicine.storage_requirements:
                continue
            if (b.expiry_date - inputs.ref_date).days <= transit_days + DONOR_RESERVE_DAYS:
                continue
            eligible_qty += b.quantity
        eligible = min(surplus, eligible_qty)
        if eligible > best_surplus:
            best_surplus = eligible
            best_donor_name = oi.facility.facility_name
    return best_donor_name, best_surplus


def _build_metrics(
    inputs: _SimulationInputs,
    usable: int,
    demand: float,
    lt: int,
    safety: int,
    exp_shift: int,
    demand_source: str = "prediction",
) -> SimulationMetrics:
    """Compute DOS/risk/stockout metrics for one demand/lead-time scenario."""
    inv = inputs.inv
    so = evaluate_stockout(
        usable_stock=usable,
        average_daily_demand=demand,
        lead_time_days=lt,
        safety_stock=safety,
        ref_date=inputs.ref_date,
        criticality=inv.medicine.criticality,
        incoming_orders=inputs.incoming,
    )
    proc = calculate_procurement(
        usable_stock=usable,
        daily_demand=demand,
        safety_stock=safety,
        lead_time_days=lt,
        planning_period_days=SIMULATION_PLANNING_PERIOD_DAYS,
        confirmed_incoming_qty=inputs.incoming_qty,
        planned_redistribution_in_qty=0,
        unit_price=inv.medicine.unit_price,
        ref_date=inputs.ref_date,
        predicted_stockout_date=so.predicted_stockout_date,
    )
    exp_30_qty = sum(
        b.quantity
        for b in inputs.batches
        if 0 < ((b.expiry_date + timedelta(days=exp_shift)) - inputs.ref_date).days <= 30
    )
    best_donor_name, best_surplus = _find_best_donor(inputs)
    need = max(0, int(round(demand * SUGGESTED_TRANSFER_COVER_DAYS)) + safety - usable)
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


def _apply_scenario_overrides(
    inputs: _SimulationInputs, req: SimulationRequest
) -> tuple[int, float, int, int, str]:
    """Resolve simulated usable/demand/lead-time/safety from request overrides."""
    sim_usable = req.current_inventory_override if req.current_inventory_override is not None else inputs.orig_usable
    base_demand = req.daily_demand_override if req.daily_demand_override is not None else inputs.orig_demand
    sim_demand = max(0.1, round(base_demand * (1.0 + req.demand_multiplier_pct / 100.0), 2))
    sim_lt = req.lead_time_days_override if req.lead_time_days_override is not None else inputs.lead_time
    sim_safety = req.safety_stock_override if req.safety_stock_override is not None else inputs.orig_safety
    sim_source = "override" if req.daily_demand_override is not None else inputs.orig_demand_source
    return sim_usable, sim_demand, sim_lt, sim_safety, sim_source


def _fmt_dos(value: float | None) -> str:
    """Format days-of-stock for display: value with 1dp, or 'N/A' when unbounded/unknown."""
    return f"{value}d" if value is not None else "unbounded (no demand)"


def _summarize_delta(original: SimulationMetrics, simulated: SimulationMetrics) -> tuple[float | None, int, str]:
    """Compute DOS/procurement deltas and the human-readable scenario summary."""
    if simulated.days_of_stock is None or original.days_of_stock is None:
        delta_dos = None
    else:
        delta_dos = round(simulated.days_of_stock - original.days_of_stock, 2)
    delta_proc = simulated.recommended_procurement_qty - original.recommended_procurement_qty
    delta_text = f"{delta_dos:+.1f} day shift" if delta_dos is not None else "unbounded-coverage change"
    summary = (
        f"Simulated scenario changes Days of Stock from {_fmt_dos(original.days_of_stock)} ({original.risk_level}) "
        f"to {_fmt_dos(simulated.days_of_stock)} ({simulated.risk_level}), a {delta_text}. "
        f"30-day procurement requirement changes by {delta_proc:+d} units."
    )
    return delta_dos, delta_proc, summary


def run_simulation(db: Session, req: SimulationRequest) -> SimulationResponse | None:
    """
    What-if demand/stock/lead-time scenario for one facility-medicine pair.

    Returns None when no inventory row matches; otherwise baseline vs
    simulated DOS, risk, and procurement deltas with no database writes.
    """
    inputs = _load_simulation_inputs(db, req)
    if inputs is None:
        return None
    inv = inputs.inv
    original = _build_metrics(
        inputs,
        inputs.orig_usable, inputs.orig_demand, inputs.lead_time, inputs.orig_safety, 0, inputs.orig_demand_source,
    )
    sim_usable, sim_demand, sim_lt, sim_safety, sim_source = _apply_scenario_overrides(inputs, req)
    simulated = _build_metrics(inputs, sim_usable, sim_demand, sim_lt, sim_safety, req.expiry_days_shift, sim_source)
    delta_dos, delta_proc, summary = _summarize_delta(original, simulated)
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
