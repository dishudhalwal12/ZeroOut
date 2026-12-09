"""Procurement recommendations from forecasts, incoming POs and transfers."""

from datetime import date
from typing import List, Optional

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
from app.services._common import get_average_lead_time, get_usable_stock_map
from app.services.predictions_service import run_predictions


def analyze_procurement(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    planning_period_days: int = 30,
) -> List[Recommendation]:
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    if db.query(Prediction).count() == 0:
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
        Recommendation.status == "pending",
    )

    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
        po_q = po_q.filter(PurchaseOrder.facility_id == facility_id)
        tr_q = tr_q.filter(Transfer.destination_facility_id == facility_id)
        rec_q = rec_q.filter(Recommendation.facility_id == facility_id)
    if medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == medicine_id)
        po_q = po_q.filter(PurchaseOrder.medicine_id == medicine_id)
        tr_q = tr_q.filter(Transfer.medicine_id == medicine_id)
        rec_q = rec_q.filter(Recommendation.medicine_id == medicine_id)

    pred_map = {(p.facility_id, p.medicine_id): p for p in pred_q.all()}
    po_map = {
        (fid, mid): int(qty or 0)
        for fid, mid, qty in po_q.group_by(PurchaseOrder.facility_id, PurchaseOrder.medicine_id).all()
    }
    tr_map = {
        (fid, mid): int(qty or 0)
        for fid, mid, qty in tr_q.group_by(Transfer.destination_facility_id, Transfer.medicine_id).all()
    }
    existing_map = {(r.facility_id, r.medicine_id): r for r in rec_q.all()}

    results: List[Recommendation] = []
    for inv in inventories:
        key = (inv.facility_id, inv.medicine_id)
        usable = usable_map.get(inv.id, 0)
        pred = pred_map.get(key)
        daily_demand = pred.predicted_daily_demand if pred else 2.0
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

        # Prevent duplicate pending procurement recommendations
        existing = existing_map.get(key)

        if plan.recommended_quantity > 0:
            if existing:
                existing.recommended_quantity = plan.recommended_quantity
                existing.priority = plan.urgency
                existing.explanation = plan.explanation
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
                    explanation=plan.explanation,
                    status="pending",
                    estimated_cost=plan.estimated_cost,
                    required_by_date=plan.required_by_date,
                )
                db.add(rec)
                results.append(rec)
        elif existing:
            db.delete(existing)

    db.flush()
    rec_ids = [r.id for r in results if r.id is not None]
    db.commit()
    if rec_ids:
        return db.query(Recommendation).filter(Recommendation.id.in_(rec_ids)).all()
    return results
