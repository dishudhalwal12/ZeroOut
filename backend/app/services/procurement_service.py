"""Procurement recommendations from forecasts, incoming POs and transfers."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.algorithms.procurement import ProcurementPlan, calculate_procurement
from app.models import (
    Facility,
    Inventory,
    Medicine,
    Prediction,
    PurchaseOrder,
    Recommendation,
    Transfer,
)
from app.services._common import get_average_lead_time, get_usable_stock_map, history_demand_map, predictions_are_stale
from app.services.predictions_service import run_predictions


@dataclass(frozen=True)
class _ProcurementState:
    """Bulk-loaded maps analyze_procurement evaluates every inventory row against."""

    ref_date: date
    lead_time: int
    usable_map: dict[int, int]
    pred_map: dict[tuple[int, int], Prediction]
    po_map: dict[tuple[int, int], int]
    tr_map: dict[tuple[int, int], int]
    existing_map: dict[tuple[int, int], Recommendation]
    open_po_keys: set[tuple[int, int]]
    history_demand: dict[tuple[int, int], float]


def _load_procurement_state(
    db: Session, facility_id: int | None, medicine_id: int | None, ref_date: date
) -> _ProcurementState:
    """Refresh stale predictions, then bulk-load every map the analysis needs."""
    lead_time = get_average_lead_time(db)
    if predictions_are_stale(db, facility_id=facility_id, medicine_id=medicine_id):
        run_predictions(db, facility_id=facility_id, medicine_id=medicine_id)

    pred_q = db.query(Prediction)
    po_q = db.query(
        PurchaseOrder.facility_id,
        PurchaseOrder.medicine_id,
        func.coalesce(func.sum(PurchaseOrder.quantity), 0),
    ).filter(PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]))
    tr_q = db.query(
        Transfer.destination_facility_id,
        Transfer.medicine_id,
        func.coalesce(func.sum(Transfer.quantity), 0),
    ).filter(Transfer.status.in_(["proposed", "approved", "in_transit"]))
    rec_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "procurement",
        Recommendation.status.in_(["pending", "approved"]),
    )
    open_po_q = db.query(PurchaseOrder.facility_id, PurchaseOrder.medicine_id).filter(
        PurchaseOrder.status.in_(["pending", "confirmed", "ordered", "in_transit"])
    )
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
        po_q = po_q.filter(PurchaseOrder.facility_id == facility_id)
        tr_q = tr_q.filter(Transfer.destination_facility_id == facility_id)
        rec_q = rec_q.filter(Recommendation.facility_id == facility_id)
        open_po_q = open_po_q.filter(PurchaseOrder.facility_id == facility_id)
    if medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == medicine_id)
        po_q = po_q.filter(PurchaseOrder.medicine_id == medicine_id)
        tr_q = tr_q.filter(Transfer.medicine_id == medicine_id)
        rec_q = rec_q.filter(Recommendation.medicine_id == medicine_id)
        open_po_q = open_po_q.filter(PurchaseOrder.medicine_id == medicine_id)

    existing_map: dict[tuple[int, int], Recommendation] = {}
    for r in rec_q.order_by(Recommendation.id.desc()).all():
        # Newest first: an approved rec wins over an older pending one.
        existing_map.setdefault((r.facility_id, r.medicine_id), r)
    return _ProcurementState(
        ref_date=ref_date,
        lead_time=lead_time,
        usable_map={},  # filled by caller once inventories are loaded
        pred_map={(p.facility_id, p.medicine_id): p for p in pred_q.all()},
        po_map={
            (fid, mid): int(qty or 0)
            for fid, mid, qty in po_q.group_by(PurchaseOrder.facility_id, PurchaseOrder.medicine_id).all()
        },
        tr_map={
            (fid, mid): int(qty or 0)
            for fid, mid, qty in tr_q.group_by(Transfer.destination_facility_id, Transfer.medicine_id).all()
        },
        existing_map=existing_map,
        open_po_keys={(fid, mid) for fid, mid in open_po_q.all()},
        history_demand=history_demand_map(db, ref_date),
    )


def _with_usable_map(state: _ProcurementState, usable_map: dict[int, int]) -> _ProcurementState:
    """Return a copy of the loaded state with the usable-stock map filled in."""
    return _ProcurementState(
        ref_date=state.ref_date,
        lead_time=state.lead_time,
        usable_map=usable_map,
        pred_map=state.pred_map,
        po_map=state.po_map,
        tr_map=state.tr_map,
        existing_map=state.existing_map,
        open_po_keys=state.open_po_keys,
        history_demand=state.history_demand,
    )


def _load_inventories(
    db: Session, facility_id: int | None, medicine_id: int | None
) -> list[Inventory]:
    """Active facility/medicine inventory rows in scope (eager-loaded relations)."""
    inv_q = (
        db.query(Inventory)
        .join(Facility)
        .join(Medicine)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
        .filter(
            Facility.is_active.is_(True),
            Medicine.is_active.is_(True),
        )
    )
    if facility_id is not None:
        inv_q = inv_q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        inv_q = inv_q.filter(Inventory.medicine_id == medicine_id)
    return inv_q.all()


def _evaluate_item_shortage(
    state: _ProcurementState, inv: Inventory, planning_period_days: int
) -> tuple[ProcurementPlan, str]:
    """Size the purchase plan for one inventory row and label its demand source."""
    key = (inv.facility_id, inv.medicine_id)
    usable = state.usable_map.get(inv.id, 0)
    pred = state.pred_map.get(key)
    if pred is not None:
        daily_demand = pred.predicted_daily_demand
        demand_source = "prediction"
    elif key in state.history_demand:
        daily_demand = state.history_demand[key]
        demand_source = "consumption_history"
    else:
        daily_demand = 0.0
        demand_source = "default_fallback"
    plan = calculate_procurement(
        usable_stock=usable,
        daily_demand=daily_demand,
        safety_stock=inv.medicine.minimum_safety_stock,
        lead_time_days=state.lead_time,
        planning_period_days=planning_period_days,
        confirmed_incoming_qty=state.po_map.get(key, 0),
        planned_redistribution_in_qty=state.tr_map.get(key, 0),
        unit_price=inv.medicine.unit_price,
        ref_date=state.ref_date,
        predicted_stockout_date=pred.predicted_stockout_date if pred else None,
    )
    return plan, demand_source


def _reconcile_recommendation(
    db: Session, state: _ProcurementState, inv: Inventory, plan: ProcurementPlan, demand_source: str
) -> Recommendation | None:
    """Create/update/delete the pending recommendation for one pair (deduplicated).

    Returns the recommendation to include in results, or None when the pair
    is skipped (approved rec exists, open PO covers it, or need vanished).
    """
    key = (inv.facility_id, inv.medicine_id)
    existing = state.existing_map.get(key)
    has_open_po = key in state.open_po_keys
    explanation = f"{plan.explanation} [demand_source: {demand_source}]"
    if plan.recommended_quantity > 0:
        if existing is not None and existing.status == "approved":
            return None
        if has_open_po:
            return None
        if existing:
            existing.recommended_quantity = plan.recommended_quantity
            existing.priority = plan.urgency
            existing.explanation = explanation
            existing.estimated_cost = plan.estimated_cost
            existing.required_by_date = plan.required_by_date
            return existing
        rec = Recommendation(
            facility_id=inv.facility_id,
            medicine_id=inv.medicine_id,
            recommendation_type="procurement",
            recommended_quantity=plan.recommended_quantity,
            priority=plan.urgency,
            explanation=explanation,
            status="pending",
            estimated_cost=plan.estimated_cost,
            required_by_date=plan.required_by_date,
        )
        db.add(rec)
        return rec
    if existing is not None and existing.status == "pending" and not has_open_po:
        db.delete(existing)
    return None


def analyze_procurement(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    planning_period_days: int = 30,
) -> list[Recommendation]:
    """Create/update procurement recommendations for the requested scope.

    Refreshes stale predictions first; sizes orders via calculate_procurement
    (stock, confirmed POs, planned transfers). Deduplicates against pending/
    approved recommendations and open POs, and deletes pending rows whose
    need has disappeared. Returns the persisted Recommendation rows.
    """
    ref_date = date.today()
    state = _load_procurement_state(db, facility_id, medicine_id, ref_date)
    inventories = _load_inventories(db, facility_id, medicine_id)
    if not inventories:
        return []
    state = _with_usable_map(state, get_usable_stock_map(db, inventories, ref_date))

    results: list[Recommendation] = []
    for inv in inventories:
        plan, demand_source = _evaluate_item_shortage(state, inv, planning_period_days)
        rec = _reconcile_recommendation(db, state, inv, plan, demand_source)
        if rec is not None:
            results.append(rec)
    db.flush()
    rec_ids = [r.id for r in results if r.id is not None]
    db.commit()
    if rec_ids:
        return db.query(Recommendation).filter(Recommendation.id.in_(rec_ids)).all()
    return results



