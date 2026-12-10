"""Redistribution analysis (OR-Tools proposals persisted as recommendations)."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.algorithms.optimization import (
    DonorBatchOption,
    OptimizedTransferPlan,
    ReceiverNeed,
    estimate_transport_days,
    haversine_km,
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
from app.utils.queries import get_facility_and_medicine_maps

# A donor must keep its safety stock plus this many days of its own demand.
DONOR_RESERVE_DAYS = 7


@dataclass(frozen=True)
class _NetworkState:
    """Bulk-loaded network snapshot the redistribution analysis optimizes over."""

    ref_date: date
    medicines: list[Medicine]
    inventories_by_med: dict[int, list[Inventory]]
    usable_map: dict[int, int]
    pred_map: dict[tuple[int, int], Prediction]
    history_demand: dict[tuple[int, int], float]
    batches_by_inv: dict[int, list[MedicineBatch]]
    demand_source_by_receiver: dict[tuple[int, int], str]


def _load_network_state(db: Session, req: RedistributionAnalyzeRequest, ref_date: date) -> _NetworkState:
    """Refresh stale predictions and bulk-load medicines, inventories, batches."""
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

    batches_by_inv: dict[int, list[MedicineBatch]] = {}
    inv_ids = [inv.id for inv in all_inventories]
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

    inventories_by_med: dict[int, list[Inventory]] = {}
    for inv in all_inventories:
        inventories_by_med.setdefault(inv.medicine_id, []).append(inv)
    return _NetworkState(
        ref_date=ref_date,
        medicines=medicines,
        inventories_by_med=inventories_by_med,
        usable_map=usable_map,
        pred_map=pred_map,
        history_demand=history_demand,
        batches_by_inv=batches_by_inv,
        demand_source_by_receiver={},
    )


def _resolve_pair_demand(
    state: _NetworkState, inv: Inventory, med: Medicine
) -> tuple[float, str, str]:
    """Daily demand + source + risk tier for one pair (prediction → history → fallback)."""
    key = (inv.facility_id, med.id)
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
    state.demand_source_by_receiver[key] = demand_source
    return daily_demand, demand_source, (pred.risk_level if pred else "Medium")


def _classify_pair(
    state: _NetworkState, inv: Inventory, med: Medicine, planning_days: int
) -> tuple[list[DonorBatchOption], ReceiverNeed | None]:
    """Classify one pair as donor batch options, a receiver need, or neither."""
    usable = state.usable_map.get(inv.id, 0)
    daily_demand, _source, risk = _resolve_pair_demand(state, inv, med)
    dos = (usable / daily_demand) if daily_demand > 0 else float("inf")
    # Receiver if Critical/High or DOS < planning_days
    if risk in ("Critical", "High") or dos < planning_days:
        target_stock = int(round(daily_demand * planning_days)) + med.minimum_safety_stock
        req_qty = max(0, target_stock - usable)
        if req_qty > 0:
            return [], ReceiverNeed(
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
        return [], None
    # Potential donor: must retain safety_stock + 7 days of own demand
    reserve_buffer = med.minimum_safety_stock + int(round(daily_demand * DONOR_RESERVE_DAYS))
    eligible_surplus = max(0, usable - reserve_buffer)
    if eligible_surplus <= 0:
        return [], None
    donors = [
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
        for b in state.batches_by_inv.get(inv.id, [])
    ]
    return donors, None


def _build_transfer_candidates(
    state: _NetworkState, med: Medicine, planning_days: int
) -> tuple[list[DonorBatchOption], list[ReceiverNeed]]:
    """Donor batch options and receiver needs for one medicine across the network."""
    donors: list[DonorBatchOption] = []
    receivers: list[ReceiverNeed] = []
    for inv in state.inventories_by_med.get(med.id, []):
        pair_donors, receiver = _classify_pair(state, inv, med, planning_days)
        donors.extend(pair_donors)
        if receiver is not None:
            receivers.append(receiver)
    return donors, receivers


def _persist_proposals(
    db: Session, state: _NetworkState, med: Medicine, plans: list[OptimizedTransferPlan]
) -> list[RedistributionProposalOut]:
    """Persist optimized plans as pending recommendations and serialize them."""
    proposals: list[RedistributionProposalOut] = []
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
        proposals.append(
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
                demand_source=state.demand_source_by_receiver.get(
                    (p.destination_facility_id, med.id), "prediction"
                ),
            )
        )
    return proposals


def analyze_redistribution(
    db: Session,
    req: RedistributionAnalyzeRequest,
) -> list[RedistributionProposalOut]:
    """Build donor/receiver sets, optimize, and persist pending proposals.

    Refreshes stale predictions first; donors must keep safety stock plus
    7 days of demand, receivers are Critical/High or below planning_days
    of cover. Old pending redistribution recommendations for the medicine
    scope are replaced atomically in the same transaction.
    """
    ref_date = date.today()
    state = _load_network_state(db, req, ref_date)
    all_proposals: list[RedistributionProposalOut] = []
    for med in state.medicines:
        donors, receivers = _build_transfer_candidates(state, med, req.planning_days)
        plans = optimize_redistribution(
            donors=donors,
            receivers=receivers,
            ref_date=ref_date,
            weight_transport_cost=req.weight_transport_cost,
            weight_unmet_demand=req.weight_unmet_demand,
            weight_expiry_saving=req.weight_expiry_saving,
        )
        all_proposals.extend(_persist_proposals(db, state, med, plans))
    db.commit()
    return all_proposals


def _serialize_persisted_proposal(
    r: Recommendation,
    src: Facility,
    dst: Facility,
    med: Medicine,
    batch: MedicineBatch,
    d_before: int,
    r_before: int,
    ref_date: date,
) -> RedistributionProposalOut:
    """Serialize one persisted redistribution recommendation with live stock context."""
    dist_km = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
    t_days = estimate_transport_days(dist_km)
    days_exp = (batch.expiry_date - ref_date).days
    return RedistributionProposalOut(
        id=r.id,
        source_facility_id=src.id,
        source_facility_name=src.facility_name,
        destination_facility_id=dst.id,
        destination_facility_name=dst.facility_name,
        medicine_id=med.id,
        medicine_name=med.medicine_name,
        batch_id=batch.id,
        batch_number=batch.batch_number,
        batch_expiry_date=batch.expiry_date,
        recommended_quantity=r.recommended_quantity,
        distance_km=dist_km,
        estimated_transport_days=t_days,
        donor_stock_before=d_before,
        donor_stock_after=max(0, d_before - r.recommended_quantity),
        donor_safety_stock=med.minimum_safety_stock,
        receiver_stock_before=r_before,
        receiver_stock_after=r_before + r.recommended_quantity,
        expiry_validation=f"Valid ({days_exp}d remaining)",
        expected_benefit="Prevents shortage while preserving donor safety stock",
        validation_status="Validated" if days_exp > 7 else "Review",
        reason=r.explanation,
        priority=r.priority,
        status=r.status,
    )


def list_persisted_proposals(
    db: Session,
    facility_id: int | None,
    medicine_id: int | None,
    limit: int,
    offset: int,
) -> list[RedistributionProposalOut]:
    """Persisted redistribution proposals in scope, serialized for the API."""
    q = db.query(Recommendation).filter(Recommendation.recommendation_type == "redistribution")
    if facility_id is not None:
        q = q.filter(
            or_(Recommendation.facility_id == facility_id, Recommendation.source_facility_id == facility_id)
        )
    if medicine_id is not None:
        q = q.filter(Recommendation.medicine_id == medicine_id)
    recs = q.order_by(Recommendation.id.desc()).offset(offset).limit(limit).all()

    ref_date = date.today()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    batch_ids = [r.batch_id for r in recs if r.batch_id is not None]
    batch_map = (
        {b.id: b for b in db.query(MedicineBatch).filter(MedicineBatch.id.in_(batch_ids)).all()}
        if batch_ids
        else {}
    )
    fac_ids = list({fid for r in recs for fid in (r.source_facility_id, r.facility_id) if fid is not None})
    med_ids = list({r.medicine_id for r in recs})
    invs = (
        db.query(Inventory)
        .filter(Inventory.facility_id.in_(fac_ids), Inventory.medicine_id.in_(med_ids))
        .all()
        if fac_ids and med_ids
        else []
    )
    inv_map = {(inv.facility_id, inv.medicine_id): inv for inv in invs}
    usable_map = get_usable_stock_map(db, invs, ref_date)

    out: list[RedistributionProposalOut] = []
    for r in recs:
        src = fac_map.get(r.source_facility_id) if r.source_facility_id else None
        dst = fac_map.get(r.facility_id)
        med = med_map.get(r.medicine_id)
        batch = batch_map.get(r.batch_id) if r.batch_id else None
        if not (src and dst and med and batch):
            continue
        src_inv = inv_map.get((src.id, med.id))
        dst_inv = inv_map.get((dst.id, med.id))
        d_before = usable_map.get(src_inv.id, 0) if src_inv else 0
        r_before = usable_map.get(dst_inv.id, 0) if dst_inv else 0
        out.append(_serialize_persisted_proposal(r, src, dst, med, batch, d_before, r_before, ref_date))
    return out
