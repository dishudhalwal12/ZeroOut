"""Redistribution analysis (OR-Tools proposals persisted as recommendations)."""

from datetime import date

from sqlalchemy.orm import Session, joinedload

from app.algorithms.optimization import (
    DonorBatchOption,
    ReceiverNeed,
    optimize_redistribution,
)
from app.models import (
    Facility,
    Inventory,
    Medicine,
    MedicineBatch,
    Prediction,
    Recommendation,
)
from app.schemas import RedistributionAnalyzeRequest, RedistributionProposalOut
from app.services._common import get_usable_stock_map, history_demand_map, predictions_are_stale
from app.services.predictions_service import run_predictions


def analyze_redistribution(
    db: Session,
    req: RedistributionAnalyzeRequest,
) -> list[RedistributionProposalOut]:
    """
    Build donor/receiver sets, optimize, and persist pending proposals.

    Refreshes stale predictions first; donors must keep safety stock plus
    7 days of demand, receivers are Critical/High or below planning_days
    of cover. Old pending redistribution recommendations for the medicine
    scope are replaced atomically in the same transaction.
    """
    ref_date = date.today()
    # Refresh predictions when missing or stale vs latest stock mutations.
    if predictions_are_stale(db, medicine_id=req.medicine_id):
        run_predictions(db, medicine_id=req.medicine_id)

    med_query = db.query(Medicine).filter(Medicine.is_active.is_(True))
    if req.medicine_id is not None:
        med_query = med_query.filter(Medicine.id == req.medicine_id)
    medicines = med_query.all()

    # Clear old pending redistribution recommendations for targeted medicines
    del_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "redistribution",
        Recommendation.status == "pending",
    )
    if req.medicine_id is not None:
        del_q = del_q.filter(Recommendation.medicine_id == req.medicine_id)
    del_q.delete(synchronize_session=False)

    all_inventories_q = (
        db.query(Inventory)
        .join(Facility)
        .options(joinedload(Inventory.facility))
        .filter(Facility.is_active.is_(True))
    )
    if req.medicine_id is not None:
        all_inventories_q = all_inventories_q.filter(Inventory.medicine_id == req.medicine_id)
    all_inventories = all_inventories_q.all()

    usable_map = get_usable_stock_map(db, all_inventories, ref_date)

    pred_q = db.query(Prediction)
    if req.medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == req.medicine_id)
    pred_map: dict[tuple[int, int], Prediction] = {
        (p.facility_id, p.medicine_id): p for p in pred_q.all()
    }
    history_demand = history_demand_map(db, ref_date)
    demand_source_by_receiver: dict[tuple[int, int], str] = {}

    inv_ids = [inv.id for inv in all_inventories]
    batches_by_inv: dict[int, list[MedicineBatch]] = {}
    if inv_ids:
        all_batches = (
            db.query(MedicineBatch)
            .filter(
                MedicineBatch.inventory_id.in_(inv_ids),
                MedicineBatch.quantity > 0,
                MedicineBatch.expiry_date > ref_date,
            )
            .order_by(MedicineBatch.expiry_date.asc())
            .all()
        )
        for b in all_batches:
            batches_by_inv.setdefault(b.inventory_id, []).append(b)

    invs_by_med: dict[int, list[Inventory]] = {}
    for inv in all_inventories:
        invs_by_med.setdefault(inv.medicine_id, []).append(inv)

    all_proposals: list[RedistributionProposalOut] = []

    for med in medicines:
        inventories = invs_by_med.get(med.id, [])
        donors: list[DonorBatchOption] = []
        receivers: list[ReceiverNeed] = []

        for inv in inventories:
            usable = usable_map.get(inv.id, 0)
            pred = pred_map.get((inv.facility_id, med.id))
            if pred is not None:
                daily_demand = pred.predicted_daily_demand
                demand_source_by_receiver[(inv.facility_id, med.id)] = "prediction"
            elif (inv.facility_id, med.id) in history_demand:
                daily_demand = history_demand[(inv.facility_id, med.id)]
                demand_source_by_receiver[(inv.facility_id, med.id)] = "consumption_history"
            else:
                daily_demand = 0.0
                demand_source_by_receiver[(inv.facility_id, med.id)] = "default_fallback"
            risk = pred.risk_level if pred else "Medium"

            # Receiver if Critical/High or DOS < planning_days
            dos = (usable / daily_demand) if daily_demand > 0 else float("inf")
            if risk in ("Critical", "High") or dos < req.planning_days:
                target_stock = int(round(daily_demand * req.planning_days)) + med.minimum_safety_stock
                req_qty = max(0, target_stock - usable)
                if req_qty > 0:
                    receivers.append(
                        ReceiverNeed(
                            facility_id=inv.facility_id,
                            facility_name=inv.facility.facility_name,
                            latitude=inv.facility.latitude,
                            longitude=inv.facility.longitude,
                            usable_stock=usable,
                            safety_stock=med.minimum_safety_stock,
                            daily_demand=daily_demand,
                            requirement_qty=req_qty,
                            storage_requirements=med.storage_requirements,
                        )
                    )
            else:
                # Potential donor: must retain safety_stock + 7 days of own demand
                reserve_buffer = med.minimum_safety_stock + int(round(daily_demand * 7))
                eligible_surplus = max(0, usable - reserve_buffer)
                if eligible_surplus > 0:
                    batches = batches_by_inv.get(inv.id, [])
                    for b in batches:
                        donors.append(
                            DonorBatchOption(
                                facility_id=inv.facility_id,
                                facility_name=inv.facility.facility_name,
                                latitude=inv.facility.latitude,
                                longitude=inv.facility.longitude,
                                total_usable_stock=usable,
                                safety_stock=med.minimum_safety_stock,
                                eligible_surplus=eligible_surplus,
                                batch_id=b.id,
                                batch_number=b.batch_number,
                                batch_quantity=b.quantity,
                                batch_expiry_date=b.expiry_date,
                                storage_requirements=b.storage_requirements,
                            )
                        )

        plans = optimize_redistribution(
            donors=donors,
            receivers=receivers,
            ref_date=ref_date,
            weight_transport_cost=req.weight_transport_cost,
            weight_unmet_demand=req.weight_unmet_demand,
            weight_expiry_saving=req.weight_expiry_saving,
        )

        for p in plans:
            rec = Recommendation(
                facility_id=p.destination_facility_id,
                medicine_id=med.id,
                recommendation_type="redistribution",
                recommended_quantity=p.recommended_quantity,
                priority=p.priority,
                explanation=f"{p.reason} {p.expected_benefit}",
                status="pending",
                source_facility_id=p.source_facility_id,
                batch_id=p.batch_id,
            )
            db.add(rec)
            db.flush()

            all_proposals.append(
                RedistributionProposalOut(
                    id=rec.id,
                    source_facility_id=p.source_facility_id,
                    source_facility_name=p.source_facility_name,
                    destination_facility_id=p.destination_facility_id,
                    destination_facility_name=p.destination_facility_name,
                    medicine_id=med.id,
                    medicine_name=med.medicine_name,
                    batch_id=p.batch_id,
                    batch_number=p.batch_number,
                    batch_expiry_date=p.batch_expiry_date,
                    recommended_quantity=p.recommended_quantity,
                    distance_km=p.distance_km,
                    estimated_transport_days=p.estimated_transport_days,
                    donor_stock_before=p.donor_stock_before,
                    donor_stock_after=p.donor_stock_after,
                    donor_safety_stock=p.donor_safety_stock,
                    receiver_stock_before=p.receiver_stock_before,
                    receiver_stock_after=p.receiver_stock_after,
                    expiry_validation=p.expiry_validation,
                    expected_benefit=p.expected_benefit,
                    validation_status=p.validation_status,
                    reason=p.reason,
                    priority=p.priority,
                    status="pending",
                    demand_source=demand_source_by_receiver.get(
                        (p.destination_facility_id, med.id), "prediction"
                    ),
                )
            )

    db.commit()
    return all_proposals
