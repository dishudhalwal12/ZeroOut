"""Response serializers shared by the API routers.

One naming convention (`serialize_<entity>`) for every ORM→schema mapping.
Bulk serializers batch-load facility/medicine/inventory maps once per page
(no N+1); single-row serializers accept pre-loaded maps when the caller
already has them.
"""

import json
from datetime import date

from sqlalchemy.orm import Session

from app.algorithms.expiry import classify_expiry_category
from app.models import Facility, Inventory, Medicine, MedicineBatch, Prediction, PurchaseOrder, Recommendation, Transfer
from app.schemas import (
    BatchOut,
    InventoryOut,
    PredictionOut,
    ProcurementRecommendationOut,
    PurchaseOrderOut,
    TransferOut,
)
from app.services._common import get_usable_stock, get_usable_stock_map
from app.utils.queries import get_facility_and_medicine_maps


def serialize_batch(b: MedicineBatch) -> BatchOut:
    """Serialize one batch with facility/medicine names (eager-loaded) and computed days/category."""
    ref = date.today()
    return BatchOut(
        id=b.id,
        inventory_id=b.inventory_id,
        facility_id=b.inventory.facility_id,
        facility_name=b.inventory.facility.facility_name,
        medicine_id=b.inventory.medicine_id,
        medicine_name=b.inventory.medicine.medicine_name,
        batch_number=b.batch_number,
        quantity=b.quantity,
        manufacturing_date=b.manufacturing_date,
        expiry_date=b.expiry_date,
        storage_requirements=b.storage_requirements,
        days_remaining=(b.expiry_date - ref).days,
        expiry_category=classify_expiry_category(b.expiry_date, ref),
        created_at=b.created_at,
    )


def serialize_inventory(db: Session, inv: Inventory, usable: int | None = None) -> InventoryOut:
    """Serialize one inventory row with names and usable stock (computed or bulk-supplied)."""
    if usable is None:
        usable = get_usable_stock(db, inv, date.today())
    return InventoryOut(
        id=inv.id,
        facility_id=inv.facility_id,
        facility_name=inv.facility.facility_name,
        medicine_id=inv.medicine_id,
        medicine_name=inv.medicine.medicine_name,
        medicine_code=inv.medicine.medicine_code,
        unit=inv.medicine.unit,
        criticality=inv.medicine.criticality,
        minimum_safety_stock=inv.medicine.minimum_safety_stock,
        total_quantity=inv.total_quantity,
        reserved_quantity=inv.reserved_quantity,
        available_quantity=usable,
        updated_at=inv.updated_at,
    )


def serialize_transfer(
    db: Session,
    t: Transfer,
    fac_map: dict[int, Facility] | None = None,
    med_map: dict[int, Medicine] | None = None,
    batch_map: dict[int, MedicineBatch] | None = None,
) -> TransferOut:
    """Serialize one transfer with batch-loaded facility/medicine/batch names."""
    if fac_map is None or med_map is None:
        fac_map, med_map = get_facility_and_medicine_maps(db)
    src = fac_map.get(t.source_facility_id)
    dst = fac_map.get(t.destination_facility_id)
    med = med_map.get(t.medicine_id)
    batch = (
        batch_map.get(t.batch_id)
        if batch_map is not None
        else db.query(MedicineBatch).filter(MedicineBatch.id == t.batch_id).first()
    )
    return TransferOut(
        id=t.id,
        source_facility_id=t.source_facility_id,
        source_facility_name=src.facility_name if src else "Unknown",
        destination_facility_id=t.destination_facility_id,
        destination_facility_name=dst.facility_name if dst else "Unknown",
        medicine_id=t.medicine_id,
        medicine_name=med.medicine_name if med else "Unknown",
        batch_id=t.batch_id,
        batch_number=batch.batch_number if batch else "Unknown",
        quantity=t.quantity,
        transportation_time_days=t.transportation_time_days,
        status=t.status,
        proposed_by=t.proposed_by,
        approved_by=t.approved_by,
        approved_at=t.approved_at,
        created_at=t.created_at,
    )


def parse_feature_importances(raw: str | None) -> dict[str, float]:
    """Parse stored feature-importance JSON into float values only ({} for missing/invalid/non-object)."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    result: dict[str, float] = {}
    for key, value in parsed.items():
        if isinstance(value, (int, float)):
            result[str(key)] = float(value)
    return result


def serialize_predictions(db: Session, preds: list[Prediction]) -> list[PredictionOut]:
    """Bulk-serialize predictions with one facility map, one medicine map, and one usable-stock map (no N+1)."""
    if not preds:
        return []
    fac_map, med_map = get_facility_and_medicine_maps(db)
    fac_ids = list({p.facility_id for p in preds})
    med_ids = list({p.medicine_id for p in preds})
    invs = (
        db.query(Inventory)
        .filter(Inventory.facility_id.in_(fac_ids), Inventory.medicine_id.in_(med_ids))
        .all()
    )
    inv_map = {(inv.facility_id, inv.medicine_id): inv for inv in invs}
    usable_map = get_usable_stock_map(db, invs, date.today())

    out: list[PredictionOut] = []
    for p in preds:
        fac = fac_map.get(p.facility_id)
        med = med_map.get(p.medicine_id)
        inv = inv_map.get((p.facility_id, p.medicine_id))
        usable = usable_map.get(inv.id, 0) if inv else 0
        out.append(
            PredictionOut(
                id=p.id,
                facility_id=p.facility_id,
                facility_name=fac.facility_name if fac else "Unknown",
                medicine_id=p.medicine_id,
                medicine_name=med.medicine_name if med else "Unknown",
                medicine_code=med.medicine_code if med else "",
                available_stock=usable,
                safety_stock=med.minimum_safety_stock if med else 0,
                predicted_daily_demand=p.predicted_daily_demand,
                demand_low=p.demand_low,
                demand_high=p.demand_high,
                days_of_stock=p.days_of_stock,
                dos_low=p.dos_low,
                dos_high=p.dos_high,
                predicted_stockout_date=p.predicted_stockout_date,
                stockout_date_earliest=p.stockout_date_earliest,
                stockout_date_latest=p.stockout_date_latest,
                risk_level=p.risk_level,
                model_name=p.model_name,
                mae=p.mae,
                rmse=p.rmse,
                reorder_point=p.reorder_point,
                confidence_note=p.confidence_note,
                contributing_factors=p.contributing_factors,
                model_feature_importances=parse_feature_importances(p.model_feature_importances),
                generated_at=p.generated_at,
            )
        )
    return out


def serialize_prediction(db: Session, p: Prediction) -> PredictionOut:
    """Serialize a single prediction through the shared bulk serializer."""
    return serialize_predictions(db, [p])[0]


def serialize_purchase_order(
    po: PurchaseOrder, fac: Facility | None, sup_name: str, med: Medicine | None
) -> PurchaseOrderOut:
    """Serialize one purchase order with resolved facility/supplier/medicine names."""
    return PurchaseOrderOut(
        id=po.id, facility_id=po.facility_id, facility_name=fac.facility_name if fac else "Unknown",
        supplier_id=po.supplier_id, supplier_name=sup_name, medicine_id=po.medicine_id,
        medicine_name=med.medicine_name if med else "Unknown", quantity=po.quantity,
        order_date=po.order_date, expected_delivery_date=po.expected_delivery_date, status=po.status,
        approved_by=po.approved_by, recommendation_id=po.recommendation_id,
        estimated_cost=po.estimated_cost, created_at=po.created_at,
    )


def serialize_procurement_recommendation(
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


def purchase_order_link_map(db: Session, rec_ids: list[int]) -> dict[int, PurchaseOrder]:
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
