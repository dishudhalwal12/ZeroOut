"""Procurement commands: recommendation decisions, suppliers, and PO lifecycle.

Split from procurement_service (which keeps analysis/sizing): approving a
recommendation atomically creates its linked PurchaseOrder, and receiving
a PO reconciles batch/inventory stock under row locks.
"""

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.algorithms.procurement import score_suppliers, supplier_rationale
from app.core.permissions import verify_facility_access
from app.models import (
    Facility,
    Inventory,
    Medicine,
    MedicineBatch,
    PurchaseOrder,
    Recommendation,
    Supplier,
    User,
)
from app.schemas import (
    ProcurementApproveRequest,
    ProcurementRecommendationOut,
    PurchaseOrderCreate,
    PurchaseOrderOut,
    PurchaseOrderReceiveOut,
    SupplierCreate,
)
from app.services._common import get_average_lead_time
from app.services.expiry_service import invalidate_expiry_cache
from app.services.serializers import (
    purchase_order_link_map,
    serialize_procurement_recommendation,
    serialize_purchase_order,
)
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps


def serialize_recommendation_list(db: Session, recs: list[Recommendation]) -> list[ProcurementRecommendationOut]:
    """Serialize recommendations with average lead time and linked-PO ids."""
    lt = get_average_lead_time(db)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    po_links = purchase_order_link_map(db, [r.id for r in recs if r.id is not None])
    return [
        serialize_procurement_recommendation(
            r, lt, fac_map, med_map,
            purchase_order_id=po_links[r.id].id if r.id in po_links else None,
            supplier_id=po_links[r.id].supplier_id if r.id in po_links else None,
        )
        for r in recs
    ]


def list_recommendations(
    db: Session, facility_id: int | None, limit: int, offset: int
) -> list[ProcurementRecommendationOut]:
    """Facility-scoped bounded procurement recommendation list with linked-PO status."""
    q = db.query(Recommendation).filter(Recommendation.recommendation_type == "procurement")
    if facility_id is not None:
        q = q.filter(Recommendation.facility_id == facility_id)
    recs = q.order_by(Recommendation.id.desc()).offset(offset).limit(limit).all()
    return serialize_recommendation_list(db, recs)


def _lock_pending_recommendation(db: Session, rec_id: int, action: str) -> Recommendation:
    """Load a procurement recommendation FOR UPDATE; 404 missing, 409 non-pending."""
    rec = (
        db.query(Recommendation)
        .filter(
            Recommendation.id == rec_id,
            Recommendation.recommendation_type == "procurement",
        )
        .with_for_update()
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Procurement recommendation not found")
    if rec.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Procurement recommendation cannot be {action} from status '{rec.status}'",
        )
    return rec


def _select_supplier_for_approval(
    db: Session, rec: Recommendation, payload: ProcurementApproveRequest | None
) -> tuple[Supplier, str]:
    """Explicit supplier wins; otherwise transparent multi-criteria scoring picks."""
    supplier: Supplier | None = None
    rationale = ""
    if payload is not None and payload.supplier_id is not None:
        supplier = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
        if supplier is None or not supplier.is_active:
            raise HTTPException(status_code=422, detail="Referenced supplier does not exist or is inactive")
        chosen = score_suppliers([supplier], rec.recommended_quantity)
        if chosen:
            rationale = supplier_rationale(chosen[0])
    else:
        candidates = db.query(Supplier).filter(Supplier.is_active.is_(True)).all()
        ranked = score_suppliers(candidates, rec.recommended_quantity)
        if ranked:
            supplier = db.query(Supplier).filter(Supplier.id == ranked[0].supplier_id).first()
            rationale = supplier_rationale(ranked[0])
    if supplier is None:
        raise HTTPException(status_code=422, detail="No active supplier available for procurement approval")
    return supplier, rationale


def approve_recommendation(
    db: Session, rec_id: int, payload: ProcurementApproveRequest | None, current_user: User
) -> ProcurementRecommendationOut:
    """Approve a pending recommendation and atomically create its linked PurchaseOrder."""
    rec = _lock_pending_recommendation(db, rec_id, "approved")
    supplier, rationale = _select_supplier_for_approval(db, rec, payload)
    if rationale and rationale not in rec.explanation:
        rec.explanation = f"{rec.explanation} {rationale}"
    med = db.query(Medicine).filter(Medicine.id == rec.medicine_id).first()
    estimated_cost = rec.estimated_cost
    if estimated_cost is None and med is not None:
        estimated_cost = round(rec.recommended_quantity * med.unit_price, 2)
    order_date = date.today()
    po = PurchaseOrder(
        facility_id=rec.facility_id,
        supplier_id=supplier.id,
        medicine_id=rec.medicine_id,
        quantity=rec.recommended_quantity,
        order_date=order_date,
        expected_delivery_date=order_date + timedelta(days=supplier.average_lead_time_days),
        status="confirmed",
        approved_by=current_user.id,
        recommendation_id=rec.id,
        estimated_cost=estimated_cost,
    )
    db.add(po)
    rec.status = "approved"
    db.flush()
    log_audit(
        db, current_user.id, "PROCUREMENT_APPROVED", "recommendation", rec.id,
        f"Approved procurement recommendation #{rec.id} ({rec.recommended_quantity} units); "
        f"created linked PO #{po.id} via supplier {supplier.id}.",
    )
    log_audit(
        db, current_user.id, "PO_CREATED", "purchase_order", po.id,
        f"Created PO #{po.id} from recommendation #{rec.id} for {po.quantity} units.",
    )
    db.commit()
    db.refresh(rec)
    db.refresh(po)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    return serialize_procurement_recommendation(
        rec, get_average_lead_time(db), fac_map, med_map,
        purchase_order_id=po.id, supplier_id=po.supplier_id,
    )


def reject_recommendation(db: Session, rec_id: int, current_user: User) -> ProcurementRecommendationOut:
    """Reject a pending procurement recommendation (409 on stale state)."""
    rec = _lock_pending_recommendation(db, rec_id, "rejected")
    rec.status = "rejected"
    log_audit(
        db, current_user.id, "PROCUREMENT_REJECTED", "recommendation", rec.id,
        f"Rejected procurement recommendation #{rec.id}.",
    )
    db.commit()
    db.refresh(rec)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    return serialize_procurement_recommendation(rec, get_average_lead_time(db), fac_map, med_map)


def list_suppliers(db: Session, limit: int, offset: int) -> list[Supplier]:
    """Bounded supplier list ordered by id."""
    return db.query(Supplier).order_by(Supplier.id.asc()).offset(offset).limit(limit).all()


def create_supplier(db: Session, payload: SupplierCreate, current_user: User) -> Supplier:
    """Create a supplier; audited."""
    sup = Supplier(**payload.model_dump())
    db.add(sup)
    db.flush()
    log_audit(db, current_user.id, "SUPPLIER_CREATED", "supplier", sup.id, f"Added supplier {sup.supplier_name}.")
    db.commit()
    db.refresh(sup)
    return sup


def list_purchase_orders(
    db: Session, facility_id: int | None, limit: int, offset: int
) -> list[PurchaseOrderOut]:
    """Facility-scoped bounded PO list with facility/supplier/medicine names."""
    q = db.query(PurchaseOrder)
    if facility_id is not None:
        q = q.filter(PurchaseOrder.facility_id == facility_id)
    pos = q.order_by(PurchaseOrder.id.desc()).offset(offset).limit(limit).all()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    sup_map = {s.id: s for s in db.query(Supplier).all()}
    out = []
    for po in pos:
        fac = fac_map.get(po.facility_id)
        sup = sup_map.get(po.supplier_id)
        med = med_map.get(po.medicine_id)
        out.append(serialize_purchase_order(po, fac, sup.supplier_name if sup else "Unknown", med))
    return out


def create_purchase_order(db: Session, payload: PurchaseOrderCreate, current_user: User) -> PurchaseOrderOut:
    """Create a PO against an existing supplier/facility/medicine; audited."""
    sup = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")
    if not db.query(Facility).filter(Facility.id == payload.facility_id).first():
        raise HTTPException(status_code=422, detail="Referenced facility does not exist")
    if not db.query(Medicine).filter(Medicine.id == payload.medicine_id).first():
        raise HTTPException(status_code=422, detail="Referenced medicine does not exist")
    o_date = payload.order_date or date.today()
    exp_date = payload.expected_delivery_date or (o_date + timedelta(days=sup.average_lead_time_days))
    po = PurchaseOrder(
        facility_id=payload.facility_id,
        supplier_id=payload.supplier_id,
        medicine_id=payload.medicine_id,
        quantity=payload.quantity,
        order_date=o_date,
        expected_delivery_date=exp_date,
        status="confirmed",
        approved_by=current_user.id,
    )
    db.add(po)
    db.flush()
    log_audit(
        db, current_user.id, "PO_CREATED", "purchase_order", po.id,
        f"Created PO #{po.id} for {po.quantity} units.",
    )
    db.commit()
    db.refresh(po)
    fac = db.query(Facility).filter(Facility.id == po.facility_id).first()
    med = db.query(Medicine).filter(Medicine.id == po.medicine_id).first()
    return serialize_purchase_order(po, fac, sup.supplier_name, med)


def receive_purchase_order(db: Session, po_id: int, current_user: User) -> PurchaseOrderReceiveOut:
    """Mark a PO received and atomically add stock under row locks; audited."""
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).with_for_update().first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    verify_facility_access(current_user, po.facility_id)
    if po.status == "received":
        raise HTTPException(status_code=400, detail="Purchase order already received")
    # Lock the target Inventory (then its existing batches, ordered by id)
    # before crediting stock, so back-to-back receipts cannot lose updates.
    inv = (
        db.query(Inventory)
        .filter(Inventory.facility_id == po.facility_id, Inventory.medicine_id == po.medicine_id)
        .order_by(Inventory.id.asc())
        .with_for_update()
        .first()
    )
    if not inv:
        inv = Inventory(facility_id=po.facility_id, medicine_id=po.medicine_id, total_quantity=0, reserved_quantity=0)
        db.add(inv)
        db.flush()
    else:
        db.query(MedicineBatch).filter(
            MedicineBatch.inventory_id == inv.id
        ).order_by(MedicineBatch.id.asc()).with_for_update().all()
    inv.total_quantity += po.quantity
    med = db.query(Medicine).filter(Medicine.id == po.medicine_id).first()
    db.add(
        MedicineBatch(
            inventory_id=inv.id,
            batch_number=f"PO-{po.id}-{date.today().strftime('%Y%m%d')}",
            quantity=po.quantity,
            manufacturing_date=date.today(),
            expiry_date=date.today() + timedelta(days=med.default_shelf_life_days if med else 365),
            storage_requirements=med.storage_requirements if med else "Room Temperature (15-25C)",
        )
    )
    po.status = "received"
    log_audit(
        db, current_user.id, "PO_RECEIVED", "purchase_order", po.id,
        f"Received PO #{po.id} (+{po.quantity} units).",
    )
    db.commit()
    invalidate_expiry_cache()
    return PurchaseOrderReceiveOut(status="received", purchase_order_id=po.id)
