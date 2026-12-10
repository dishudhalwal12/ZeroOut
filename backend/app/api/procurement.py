"""
Procurement and purchase-order endpoints (prefix /api).

Analysis delegates to procurement_service; approving a recommendation
atomically creates its linked PurchaseOrder, and receiving a PO
reconciles batch/inventory stock under row locks.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.algorithms.procurement import score_suppliers, supplier_rationale
from app.api.procurement_helpers import po_link_map, serialize_po_row, serialize_proc_rec
from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.core.security import limiter
from app.database.session import get_db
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
    ProcurementAnalyzeRequest,
    ProcurementApproveRequest,
    ProcurementRecommendationOut,
    PurchaseOrderCreate,
    PurchaseOrderOut,
    PurchaseOrderReceiveOut,
    SupplierCreate,
    SupplierOut,
)
from app.services.intelligence_service import analyze_procurement, get_average_lead_time, invalidate_expiry_cache
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps, resolve_facility_scope

router = APIRouter(prefix="/api", tags=["Procurement & Suppliers"])


@router.post("/procurement/analyze", response_model=list[ProcurementRecommendationOut])
@limiter.limit("10/minute")
def run_procurement_analysis(
    request: Request,
    payload: ProcurementAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProcurementRecommendationOut]:
    """
    POST /api/procurement/analyze (10/min): run procurement_service for the caller's scope and serialize results.
    """
    fac_id = resolve_facility_scope(current_user, payload.facility_id)
    recs = analyze_procurement(
        db,
        facility_id=fac_id,
        medicine_id=payload.medicine_id,
        planning_period_days=payload.planning_period_days,
    )
    lt = get_average_lead_time(db)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    log_audit(
        db,
        current_user.id,
        "PROCUREMENT_ANALYZED",
        "recommendation",
        None,
        f"Generated/updated {len(recs)} procurement recommendations ({payload.planning_period_days}d horizon).",
    )
    db.commit()
    po_links = po_link_map(db, [r.id for r in recs if r.id is not None])
    return [
        serialize_proc_rec(
            r, lt, fac_map, med_map,
            purchase_order_id=po_links[r.id].id if r.id in po_links else None,
            supplier_id=po_links[r.id].supplier_id if r.id in po_links else None,
        )
        for r in recs
    ]


@router.get("/procurement/recommendations", response_model=list[ProcurementRecommendationOut])
def list_procurement_recommendations(
    facility_id: int | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProcurementRecommendationOut]:
    """GET /api/procurement/recommendations: facility-scoped bounded list with linked-PO status."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    q = db.query(Recommendation).filter(Recommendation.recommendation_type == "procurement")
    if facility_id is not None:
        q = q.filter(Recommendation.facility_id == facility_id)
    recs = q.order_by(Recommendation.id.desc()).offset(offset).limit(limit).all()
    lt = get_average_lead_time(db)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    po_links = po_link_map(db, [r.id for r in recs if r.id is not None])
    return [
        serialize_proc_rec(
            r, lt, fac_map, med_map,
            purchase_order_id=po_links[r.id].id if r.id in po_links else None,
            supplier_id=po_links[r.id].supplier_id if r.id in po_links else None,
        )
        for r in recs
    ]


@router.post("/procurement/recommendations/{rec_id}/approve", response_model=ProcurementRecommendationOut)
def approve_procurement_rec(
    rec_id: int,
    payload: ProcurementApproveRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> ProcurementRecommendationOut:
    """
    POST /api/procurement/recommendations/{id}/approve: approve and atomically create the linked PurchaseOrder (409 on stale state).
    """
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
        raise HTTPException(status_code=409, detail=f"Procurement recommendation cannot be approved from status '{rec.status}'")

    # Supplier selection: explicit supplier_id wins; otherwise transparent
    # multi-criteria scoring (lead 0.45 / price 0.30 / reliability+MOQ 0.25).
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
    log_audit(db, current_user.id, "PROCUREMENT_APPROVED", "recommendation", rec.id, f"Approved procurement recommendation #{rec.id} ({rec.recommended_quantity} units); created linked PO #{po.id} via supplier {supplier.id}.")
    log_audit(db, current_user.id, "PO_CREATED", "purchase_order", po.id, f"Created PO #{po.id} from recommendation #{rec.id} for {po.quantity} units.")
    db.commit()
    db.refresh(rec)
    db.refresh(po)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    return serialize_proc_rec(
        rec,
        get_average_lead_time(db),
        fac_map,
        med_map,
        purchase_order_id=po.id,
        supplier_id=po.supplier_id,
    )


@router.post("/procurement/recommendations/{rec_id}/reject", response_model=ProcurementRecommendationOut)
def reject_procurement_rec(
    rec_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> ProcurementRecommendationOut:
    """POST /api/procurement/recommendations/{id}/reject: reject a pending recommendation (409 on stale state)."""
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
        raise HTTPException(status_code=409, detail=f"Procurement recommendation cannot be rejected from status '{rec.status}'")
    rec.status = "rejected"
    log_audit(db, current_user.id, "PROCUREMENT_REJECTED", "recommendation", rec.id, f"Rejected procurement recommendation #{rec.id}.")
    db.commit()
    db.refresh(rec)
    fac_map, med_map = get_facility_and_medicine_maps(db)
    return serialize_proc_rec(rec, get_average_lead_time(db), fac_map, med_map)


@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Supplier]:
    """GET /api/suppliers: bounded supplier list for any authenticated user."""
    return db.query(Supplier).order_by(Supplier.id.asc()).offset(offset).limit(limit).all()


@router.post("/suppliers", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Supplier:
    """POST /api/suppliers (201, System Admin/Procurement Officer): create a supplier; audited."""
    sup = Supplier(**payload.model_dump())
    db.add(sup)
    db.flush()
    log_audit(db, current_user.id, "SUPPLIER_CREATED", "supplier", sup.id, f"Added supplier {sup.supplier_name}.")
    db.commit()
    db.refresh(sup)
    return sup


@router.get("/purchase-orders", response_model=list[PurchaseOrderOut])
def list_purchase_orders(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PurchaseOrderOut]:
    """GET /api/purchase-orders: facility-scoped bounded PO list with facility/supplier/medicine names."""
    q = db.query(PurchaseOrder)
    fac_scope = resolve_facility_scope(current_user, None)
    if fac_scope is not None:
        q = q.filter(PurchaseOrder.facility_id == fac_scope)
    pos = q.order_by(PurchaseOrder.id.desc()).offset(offset).limit(limit).all()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    sup_map = {s.id: s for s in db.query(Supplier).all()}
    out = []
    for po in pos:
        fac = fac_map.get(po.facility_id)
        sup = sup_map.get(po.supplier_id)
        med = med_map.get(po.medicine_id)
        out.append(serialize_po_row(po, fac, sup.supplier_name if sup else "Unknown", med))
    return out


@router.post("/purchase-orders", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> PurchaseOrderOut:
    """POST /api/purchase-orders (201): create a PO against an accessible facility; audited."""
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
    log_audit(db, current_user.id, "PO_CREATED", "purchase_order", po.id, f"Created PO #{po.id} for {po.quantity} units.")
    db.commit()
    db.refresh(po)

    fac = db.query(Facility).filter(Facility.id == po.facility_id).first()
    med = db.query(Medicine).filter(Medicine.id == po.medicine_id).first()
    return serialize_po_row(po, fac, sup.supplier_name, med)


@router.post("/purchase-orders/{po_id}/receive", response_model=PurchaseOrderReceiveOut)
def receive_purchase_order(
    po_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER, ROLE_FACILITY_MANAGER])
    ),
) -> PurchaseOrderReceiveOut:
    """POST /api/purchase-orders/{id}/receive: mark received and atomically add stock (row-locked); audited."""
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
    log_audit(db, current_user.id, "PO_RECEIVED", "purchase_order", po.id, f"Received PO #{po.id} (+{po.quantity} units).")
    db.commit()
    invalidate_expiry_cache()
    return PurchaseOrderReceiveOut(status="received", purchase_order_id=po.id)
