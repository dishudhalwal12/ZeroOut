"""
Procurement and purchase-order endpoints (prefix /api).

Thin HTTP layer: role gates + facility scoping only; analysis, approval
(atomic linked-PO creation), and PO receipt live in procurement_service.
"""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
)
from app.core.security import limiter
from app.database.session import get_db
from app.models import Supplier, User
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
from app.services import procurement_commands, procurement_service
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api", tags=["Procurement & Suppliers"])

_WRITE_ROLES = [ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER]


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
    recs = procurement_service.analyze_procurement(
        db,
        facility_id=fac_id,
        medicine_id=payload.medicine_id,
        planning_period_days=payload.planning_period_days,
    )
    log_audit(
        db,
        current_user.id,
        "PROCUREMENT_ANALYZED",
        "recommendation",
        None,
        f"Generated/updated {len(recs)} procurement recommendations ({payload.planning_period_days}d horizon).",
    )
    db.commit()
    return procurement_commands.serialize_recommendation_list(db, recs)


@router.get("/procurement/recommendations", response_model=list[ProcurementRecommendationOut])
def list_procurement_recommendations(
    facility_id: int | None = None,
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProcurementRecommendationOut]:
    """GET /api/procurement/recommendations: facility-scoped bounded list with linked-PO status."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    return procurement_commands.list_recommendations(db, facility_id, limit, offset)


@router.post("/procurement/recommendations/{rec_id}/approve", response_model=ProcurementRecommendationOut)
def approve_procurement_rec(
    rec_id: int,
    payload: ProcurementApproveRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> ProcurementRecommendationOut:
    """
    POST /api/procurement/recommendations/{id}/approve: approve and atomically
    create the linked PurchaseOrder (409 on stale state).
    """
    return procurement_commands.approve_recommendation(db, rec_id, payload, current_user)


@router.post("/procurement/recommendations/{rec_id}/reject", response_model=ProcurementRecommendationOut)
def reject_procurement_rec(
    rec_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> ProcurementRecommendationOut:
    """POST /api/procurement/recommendations/{id}/reject: reject a pending recommendation (409 on stale state)."""
    return procurement_commands.reject_recommendation(db, rec_id, current_user)


@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Supplier]:
    """GET /api/suppliers: bounded supplier list for any authenticated user."""
    return procurement_commands.list_suppliers(db, limit, offset)


@router.post("/suppliers", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Supplier:
    """POST /api/suppliers (201, System Admin/Procurement Officer): create a supplier; audited."""
    return procurement_commands.create_supplier(db, payload, current_user)


@router.get("/purchase-orders", response_model=list[PurchaseOrderOut])
def list_purchase_orders(
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PurchaseOrderOut]:
    """GET /api/purchase-orders: facility-scoped bounded PO list with facility/supplier/medicine names."""
    fac_scope = resolve_facility_scope(current_user, None)
    return procurement_commands.list_purchase_orders(db, fac_scope, limit, offset)


@router.post("/purchase-orders", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> PurchaseOrderOut:
    """POST /api/purchase-orders (201): create a PO against an accessible facility; audited."""
    return procurement_commands.create_purchase_order(db, payload, current_user)


@router.post("/purchase-orders/{po_id}/receive", response_model=PurchaseOrderReceiveOut)
def receive_purchase_order(
    po_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER, ROLE_FACILITY_MANAGER])
    ),
) -> PurchaseOrderReceiveOut:
    """POST /api/purchase-orders/{id}/receive: mark received and atomically add stock (row-locked); audited."""
    return procurement_commands.receive_purchase_order(db, po_id, current_user)
