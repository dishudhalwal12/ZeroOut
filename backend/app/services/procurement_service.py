"""Procurement recommendations from forecasts, incoming POs and transfers."""

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.algorithms.procurement import calculate_procurement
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


def analyze_procurement(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    planning_period_days: int = 30,
) -> list[Recommendation]:
    """
    Create/update procurement recommendations for the requested scope.

    Refreshes stale predictions first; sizes orders via calculate_procurement
    (stock, confirmed POs, planned transfers). Deduplicates against pending/
    approved recommendations and open POs, and deletes pending rows whose
    need has disappeared. Returns the persisted Recommendation rows.
    """
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    if predictions_are_stale(db, facility_id=facility_id, medicine_id=medicine_id):
        run_predictions(db, facility_id=facility_id, medicine_id=medicine_id)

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

    inventories = inv_q.all()
    if not inventories:
        return []

    usable_map = get_usable_stock_map(db, inventories, ref_date)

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

    pred_map = {(p.facility_id, p.medicine_id): p for p in pred_q.all()}
    po_map = {
        (fid, mid): int(qty or 0)
        for fid, mid, qty in po_q.group_by(PurchaseOrder.facility_id, PurchaseOrder.medicine_id).all()
    }
    tr_map = {
        (fid, mid): int(qty or 0)
        for fid, mid, qty in tr_q.group_by(Transfer.destination_facility_id, Transfer.medicine_id).all()
    }
    existing_map: dict[tuple[int, int], Recommendation] = {}
    for r in rec_q.order_by(Recommendation.id.desc()).all():
        # Newest first: an approved rec wins over an older pending one.
        existing_map.setdefault((r.facility_id, r.medicine_id), r)
    open_po_keys = {(fid, mid) for fid, mid in open_po_q.all()}
    history_demand = history_demand_map(db, ref_date)

    results: list[Recommendation] = []
    for inv in inventories:
        key = (inv.facility_id, inv.medicine_id)
        usable = usable_map.get(inv.id, 0)
        pred = pred_map.get(key)
        if pred is not None:
            daily_demand = pred.predicted_daily_demand
            demand_source = "prediction"
        elif key in history_demand:
            daily_demand = history_demand[key]
            demand_source = "consumption_history"
        else:
            daily_demand = 0.0
            demand_source = "default_fallback"
        stockout_date = pred.predicted_stockout_date if pred else None

        incoming_qty = po_map.get(key, 0)
        planned_in_transfers = tr_map.get(key, 0)

        plan = calculate_procurement(
            usable_stock=usable,
            daily_demand=daily_demand,
            safety_stock=inv.medicine.minimum_safety_stock,
            lead_time_days=lead_time,
            planning_period_days=planning_period_days,
            confirmed_incoming_qty=incoming_qty,
            planned_redistribution_in_qty=planned_in_transfers,
            unit_price=inv.medicine.unit_price,
            ref_date=ref_date,
            predicted_stockout_date=stockout_date,
        )

        # Deduplicate: never create a new pending recommendation when one is
        # already pending/approved for this pair, or an open PO exists.
        existing = existing_map.get(key)
        has_open_po = key in open_po_keys
        explanation = f"{plan.explanation} [demand_source: {demand_source}]"

        if plan.recommended_quantity > 0:
            if existing is not None and existing.status == "approved":
                continue
            if has_open_po:
                continue
            if existing:
                existing.recommended_quantity = plan.recommended_quantity
                existing.priority = plan.urgency
                existing.explanation = explanation
                existing.estimated_cost = plan.estimated_cost
                existing.required_by_date = plan.required_by_date
                results.append(existing)
            else:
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
                results.append(rec)
        elif existing is not None and existing.status == "pending" and not has_open_po:
            db.delete(existing)

    db.flush()
    rec_ids = [r.id for r in results if r.id is not None]
    db.commit()
    if rec_ids:
        return db.query(Recommendation).filter(Recommendation.id.in_(rec_ids)).all()
    return results
