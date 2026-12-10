"""Serializers for procurement/supplier/PO endpoints (extracted from procurement.py)."""


from sqlalchemy.orm import Session

from app.models import Facility, Medicine, PurchaseOrder, Recommendation
from app.schemas import ProcurementRecommendationOut, PurchaseOrderOut


def serialize_po_row(po: PurchaseOrder, fac: Facility | None, sup_name: str, med: Medicine | None) -> PurchaseOrderOut:
    """Serialize one purchase order with resolved facility/supplier/medicine names."""
    return PurchaseOrderOut(
        id=po.id, facility_id=po.facility_id, facility_name=fac.facility_name if fac else "Unknown",
        supplier_id=po.supplier_id, supplier_name=sup_name, medicine_id=po.medicine_id,
        medicine_name=med.medicine_name if med else "Unknown", quantity=po.quantity,
        order_date=po.order_date, expected_delivery_date=po.expected_delivery_date, status=po.status,
        approved_by=po.approved_by, recommendation_id=po.recommendation_id, estimated_cost=po.estimated_cost, created_at=po.created_at,
    )


def serialize_proc_rec(
    r: Recommendation,
    lead_time: int,
    fac_map: dict[int, Facility],
    med_map: dict[int, Medicine],
    purchase_order_id: int | None = None,
    supplier_id: int | None = None,
) -> ProcurementRecommendationOut:
    """Serialize one procurement recommendation, attaching linked-PO id/status when present."""
    fac = fac_map.get(r.facility_id)
    med = med_map.get(r.medicine_id)
    return ProcurementRecommendationOut(
        id=r.id,
        facility_id=r.facility_id,
        facility_name=fac.facility_name if fac else "Unknown",
        medicine_id=r.medicine_id,
        medicine_name=med.medicine_name if med else "Unknown",
        medicine_code=med.medicine_code if med else "",
        recommended_quantity=r.recommended_quantity,
        required_by_date=r.required_by_date,
        lead_time_days=lead_time,
        urgency=r.priority,
        estimated_cost=r.estimated_cost,
        explanation=r.explanation,
        status=r.status,
        purchase_order_id=purchase_order_id,
        supplier_id=supplier_id,
        created_at=r.created_at,
    )


def po_link_map(db: Session, rec_ids: list[int]) -> dict[int, PurchaseOrder]:
    """Bulk map recommendation_id -> linked PurchaseOrder for a page of recommendations (one query)."""
    if not rec_ids:
        return {}
    rows = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.recommendation_id.in_(rec_ids))
        .order_by(PurchaseOrder.id.asc())
        .all()
    )
    result: dict[int, PurchaseOrder] = {}
    for po in rows:
        if po.recommendation_id is not None:
            result.setdefault(po.recommendation_id, po)
    return result


