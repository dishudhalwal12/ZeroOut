import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.algorithms.expiry import analyze_fefo_batches
from app.algorithms.optimization import (
    DonorBatchOption,
    ReceiverNeed,
    optimize_redistribution,
)
from app.algorithms.procurement import calculate_procurement
from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.ml.forecasting import forecast_daily_demand
from app.models import (
    Alert,
    ConsumptionHistory,
    Facility,
    Inventory,
    Medicine,
    MedicineBatch,
    Prediction,
    PurchaseOrder,
    Recommendation,
    Supplier,
    Transfer,
)
from app.schemas import (
    RedistributionAnalyzeRequest,
    RedistributionProposalOut,
    SimulationMetrics,
    SimulationRequest,
    SimulationResponse,
)


def get_usable_stock(db: Session, inv: Inventory, ref_date: date) -> int:
    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    if batches:
        non_expired_qty = sum(b.quantity for b in batches if b.expiry_date > ref_date)
        return max(0, non_expired_qty - inv.reserved_quantity)
    return max(0, inv.total_quantity - inv.reserved_quantity)


def get_usable_stock_map(db: Session, inventories: List[Inventory], ref_date: date) -> Dict[int, int]:
    """Compute usable stock for a list of Inventory rows in a single aggregate query."""
    if not inventories:
        return {}
    inv_ids = [inv.id for inv in inventories]
    rows = (
        db.query(
            MedicineBatch.inventory_id,
            func.count(MedicineBatch.id),
            func.coalesce(
                func.sum(case((MedicineBatch.expiry_date > ref_date, MedicineBatch.quantity), else_=0)),
                0,
            ),
        )
        .filter(MedicineBatch.inventory_id.in_(inv_ids))
        .group_by(MedicineBatch.inventory_id)
        .all()
    )
    batch_stats = {inv_id: (cnt, int(non_exp or 0)) for inv_id, cnt, non_exp in rows}
    result: Dict[int, int] = {}
    for inv in inventories:
        stats = batch_stats.get(inv.id)
        if stats and stats[0] > 0:
            result[inv.id] = max(0, stats[1] - inv.reserved_quantity)
        else:
            result[inv.id] = max(0, inv.total_quantity - inv.reserved_quantity)
    return result


def get_average_lead_time(db: Session) -> int:
    avg_lt = db.query(func.avg(Supplier.average_lead_time_days)).filter(Supplier.is_active.is_(True)).scalar()
    return max(3, int(round(avg_lt))) if avg_lt else 7


def _get_incoming_orders(db: Session, facility_id: int, medicine_id: int, ref_date: date) -> List[IncomingStock]:
    pos = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.facility_id == facility_id,
            PurchaseOrder.medicine_id == medicine_id,
            PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
            PurchaseOrder.expected_delivery_date >= ref_date,
        )
        .all()
    )
    return [IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity) for po in pos]


def run_predictions(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
) -> List[Prediction]:
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    query = (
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
        query = query.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        query = query.filter(Inventory.medicine_id == medicine_id)

    inventories = query.all()
    if not inventories:
        return []

    usable_map = get_usable_stock_map(db, inventories, ref_date)

    # Bulk-load consumption history
    cons_q = db.query(
        ConsumptionHistory.facility_id,
        ConsumptionHistory.medicine_id,
        ConsumptionHistory.quantity_consumed,
    )
    if facility_id is not None:
        cons_q = cons_q.filter(ConsumptionHistory.facility_id == facility_id)
    if medicine_id is not None:
        cons_q = cons_q.filter(ConsumptionHistory.medicine_id == medicine_id)
    cons_rows = cons_q.order_by(ConsumptionHistory.consumption_date.asc()).all()
    series_map: Dict[Tuple[int, int], List[int]] = {}
    for fid, mid, qty in cons_rows:
        series_map.setdefault((fid, mid), []).append(qty)

    # Bulk-load incoming confirmed/approved POs
    po_q = db.query(PurchaseOrder).filter(
        PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
        PurchaseOrder.expected_delivery_date >= ref_date,
    )
    if facility_id is not None:
        po_q = po_q.filter(PurchaseOrder.facility_id == facility_id)
    if medicine_id is not None:
        po_q = po_q.filter(PurchaseOrder.medicine_id == medicine_id)
    incoming_map: Dict[Tuple[int, int], List[IncomingStock]] = {}
    for po in po_q.all():
        incoming_map.setdefault((po.facility_id, po.medicine_id), []).append(
            IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity)
        )

    # Bulk-load existing predictions & unresolved stockout alerts
    pred_q = db.query(Prediction)
    alert_q = db.query(Alert.facility_id, Alert.medicine_id).filter(
        Alert.alert_type == "stockout_risk",
        Alert.is_resolved.is_(False),
    )
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
        alert_q = alert_q.filter(Alert.facility_id == facility_id)
    if medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == medicine_id)
        alert_q = alert_q.filter(Alert.medicine_id == medicine_id)

    pred_map: Dict[Tuple[int, int], Prediction] = {
        (p.facility_id, p.medicine_id): p for p in pred_q.all()
    }
    unresolved_alerts = {(fid, mid) for fid, mid in alert_q.all()}

    generated: List[Prediction] = []
    now = datetime.now(timezone.utc)

    for inv in inventories:
        key = (inv.facility_id, inv.medicine_id)
        series = series_map.get(key, [])
        forecast = forecast_daily_demand(series)
        usable = usable_map.get(inv.id, 0)
        incoming = incoming_map.get(key, [])

        stockout = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=forecast.predicted_daily_demand,
            lead_time_days=lead_time,
            safety_stock=inv.medicine.minimum_safety_stock,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
        )

        # Upsert latest prediction per (facility_id, medicine_id)
        pred = pred_map.get(key)
        if pred is None:
            pred = Prediction(facility_id=inv.facility_id, medicine_id=inv.medicine_id)
            db.add(pred)
            pred_map[key] = pred

        pred.predicted_daily_demand = stockout.average_daily_demand
        pred.days_of_stock = stockout.days_of_stock
        pred.predicted_stockout_date = stockout.predicted_stockout_date
        pred.risk_level = stockout.risk_level
        pred.model_name = forecast.model_name
        pred.mae = forecast.mae
        pred.rmse = forecast.rmse
        pred.reorder_point = stockout.reorder_point
        pred.confidence_note = forecast.confidence_note
        pred.contributing_factors = stockout.contributing_factors
        pred.generated_at = now
        generated.append(pred)

        if stockout.risk_level in ("Critical", "High") and key not in unresolved_alerts:
            unresolved_alerts.add(key)
            db.add(
                Alert(
                    facility_id=inv.facility_id,
                    medicine_id=inv.medicine_id,
                    alert_type="stockout_risk",
                    severity=stockout.risk_level.lower(),
                    title=f"{stockout.risk_level} Stockout Risk: {inv.medicine.medicine_name} at {inv.facility.facility_code}",
                    message=(
                        f"Usable stock: {usable} {inv.medicine.unit} | "
                        f"Demand: {stockout.average_daily_demand}/day | DOS: {stockout.days_of_stock} days."
                    ),
                    is_resolved=False,
                )
            )

    db.commit()
    # Predictions feed the expiry projection's demand map; drop cached payloads
    # so expiry views never serve projections computed from stale demand.
    invalidate_expiry_cache()
    pred_ids = [p.id for p in generated if p.id is not None]
    if pred_ids:
        return db.query(Prediction).filter(Prediction.id.in_(pred_ids)).all()
    return generated


EXPIRY_CACHE_TTL_SECONDS = 10.0

# Read-only projection cache: {facility_id: (monotonic_timestamp, payload)}.
# Consumers must treat the returned mapping as immutable.
_expiry_overview_cache: Dict[Optional[int], Tuple[float, Dict]] = {}


def invalidate_expiry_cache() -> None:
    """Drop cached expiry projections after any batch/inventory mutation."""
    _expiry_overview_cache.clear()


def get_expiry_overview(db: Session, facility_id: Optional[int] = None) -> Dict:
    cached = _expiry_overview_cache.get(facility_id)
    if cached is not None and (time.monotonic() - cached[0]) < EXPIRY_CACHE_TTL_SECONDS:
        return cached[1]

    ref_date = date.today()
    query = (
        db.query(MedicineBatch)
        .join(Inventory)
        .join(Facility)
        .join(Medicine)
        .options(
            joinedload(MedicineBatch.inventory).joinedload(Inventory.facility),
            joinedload(MedicineBatch.inventory).joinedload(Inventory.medicine),
        )
    )
    if facility_id is not None:
        query = query.filter(Inventory.facility_id == facility_id)

    batches = query.all()
    counts = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    units = {"Expired": 0, "Critical": 0, "Approaching Expiry": 0, "Safe": 0}
    at_risk_items = []

    pred_q = db.query(Prediction.facility_id, Prediction.medicine_id, Prediction.predicted_daily_demand)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    demand_map: Dict[Tuple[int, int], float] = {
        (fid, mid): demand for fid, mid, demand in pred_q.all()
    }

    # Group by inventory for FEFO analysis
    by_inv: Dict[int, List[MedicineBatch]] = {}
    for b in batches:
        by_inv.setdefault(b.inventory_id, []).append(b)

    for inv_id, inv_batches in by_inv.items():
        inv = inv_batches[0].inventory
        demand_key = (inv.facility_id, inv.medicine_id)
        daily_demand = demand_map.get(demand_key, 2.0)
        demand_source = "prediction" if demand_key in demand_map else "default_fallback"

        batch_dicts = [
            {
                "id": b.id,
                "batch_number": b.batch_number,
                "quantity": b.quantity,
                "expiry_date": b.expiry_date,
            }
            for b in inv_batches
        ]
        fefo_results = analyze_fefo_batches(batch_dicts, daily_demand, ref_date)

        for b_obj, fefo in zip(sorted(inv_batches, key=lambda x: x.expiry_date), fefo_results):
            counts[fefo.expiry_category] += 1
            units[fefo.expiry_category] += fefo.quantity
            if fefo.expiry_category != "Safe" or fefo.quantity_at_risk > 0:
                at_risk_items.append(
                    {
                        "batch_id": b_obj.id,
                        "batch_number": b_obj.batch_number,
                        "facility_id": inv.facility_id,
                        "facility_name": inv.facility.facility_name,
                        "medicine_id": inv.medicine_id,
                        "medicine_name": inv.medicine.medicine_name,
                        "quantity": b_obj.quantity,
                        "expiry_date": b_obj.expiry_date,
                        "days_remaining": fefo.days_remaining,
                        "expiry_category": fefo.expiry_category,
                        "expected_consumed_before_expiry": fefo.expected_consumed_before_expiry,
                        "quantity_at_risk": fefo.quantity_at_risk,
                        "recommended_action": fefo.recommended_action,
                        "action_rationale": fefo.action_rationale,
                        "demand_source": demand_source,
                        "storage_requirements": b_obj.storage_requirements,
                    }
                )

    at_risk_items.sort(key=lambda x: x["days_remaining"])
    payload = {
        "counts": counts,
        "units": units,
        "total_batches": len(batches),
        "at_risk_batches": at_risk_items,
    }
    _expiry_overview_cache[facility_id] = (time.monotonic(), payload)
    return payload


def analyze_redistribution(
    db: Session,
    req: RedistributionAnalyzeRequest,
) -> List[RedistributionProposalOut]:
    ref_date = date.today()
    # Ensure predictions exist
    if db.query(Prediction).count() == 0:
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
    pred_map: Dict[Tuple[int, int], Prediction] = {
        (p.facility_id, p.medicine_id): p for p in pred_q.all()
    }

    inv_ids = [inv.id for inv in all_inventories]
    batches_by_inv: Dict[int, List[MedicineBatch]] = {}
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

    invs_by_med: Dict[int, List[Inventory]] = {}
    for inv in all_inventories:
        invs_by_med.setdefault(inv.medicine_id, []).append(inv)

    all_proposals: List[RedistributionProposalOut] = []

    for med in medicines:
        inventories = invs_by_med.get(med.id, [])
        donors: List[DonorBatchOption] = []
        receivers: List[ReceiverNeed] = []

        for inv in inventories:
            usable = usable_map.get(inv.id, 0)
            pred = pred_map.get((inv.facility_id, med.id))
            daily_demand = pred.predicted_daily_demand if pred else 2.0
            risk = pred.risk_level if pred else "Medium"

            # Receiver if Critical/High or DOS < planning_days
            dos = (usable / daily_demand) if daily_demand > 0 else 999.0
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
                )
            )

    db.commit()
    return all_proposals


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


def run_simulation(db: Session, req: SimulationRequest) -> Optional[SimulationResponse]:
    ref_date = date.today()
    inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == req.facility_id,
            Inventory.medicine_id == req.medicine_id,
        )
        .first()
    )
    if not inv:
        return None

    lead_time = get_average_lead_time(db)
    pred = (
        db.query(Prediction)
        .filter(
            Prediction.facility_id == req.facility_id,
            Prediction.medicine_id == req.medicine_id,
        )
        .first()
    )
    orig_demand = pred.predicted_daily_demand if pred else 2.0
    orig_usable = get_usable_stock(db, inv, ref_date)
    orig_safety = inv.medicine.minimum_safety_stock
    incoming = _get_incoming_orders(db, req.facility_id, req.medicine_id, ref_date)
    incoming_qty = sum(o.quantity for o in incoming)

    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    other_invs = (
        db.query(Inventory)
        .options(joinedload(Inventory.facility))
        .filter(Inventory.medicine_id == req.medicine_id, Inventory.facility_id != req.facility_id)
        .all()
    )
    other_usable_map = get_usable_stock_map(db, other_invs, ref_date)

    def build_metrics(
        usable: int,
        demand: float,
        lt: int,
        safety: int,
        exp_shift: int,
    ) -> SimulationMetrics:
        so = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=demand,
            lead_time_days=lt,
            safety_stock=safety,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
        )
        proc = calculate_procurement(
            usable_stock=usable,
            daily_demand=demand,
            safety_stock=safety,
            lead_time_days=lt,
            planning_period_days=30,
            confirmed_incoming_qty=incoming_qty,
            planned_redistribution_in_qty=0,
            unit_price=inv.medicine.unit_price,
            ref_date=ref_date,
            predicted_stockout_date=so.predicted_stockout_date,
        )
        exp_30_qty = sum(
            b.quantity
            for b in batches
            if 0 < ((b.expiry_date + timedelta(days=exp_shift)) - ref_date).days <= 30
        )

        # Check network donors for this medicine
        best_donor_name = None
        best_surplus = 0
        for oi in other_invs:
            o_usable = other_usable_map.get(oi.id, 0)
            surplus = max(0, o_usable - inv.medicine.minimum_safety_stock - 10)
            if surplus > best_surplus:
                best_surplus = surplus
                best_donor_name = oi.facility.facility_name

        need = max(0, int(round(demand * 14)) + safety - usable)
        suggested_qty = min(best_surplus, need) if (so.risk_level in ("Critical", "High") and best_surplus > 0) else 0

        return SimulationMetrics(
            usable_stock=usable,
            daily_demand=round(demand, 2),
            days_of_stock=so.days_of_stock,
            predicted_stockout_date=so.predicted_stockout_date,
            risk_level=so.risk_level,
            reorder_point=so.reorder_point,
            recommended_procurement_qty=proc.recommended_quantity,
            redistribution_possible=suggested_qty > 0,
            suggested_transfer_qty=suggested_qty,
            suggested_donor_facility=best_donor_name if suggested_qty > 0 else None,
            expiring_within_30d_qty=exp_30_qty,
        )

    original = build_metrics(orig_usable, orig_demand, lead_time, orig_safety, 0)

    sim_usable = req.current_inventory_override if req.current_inventory_override is not None else orig_usable
    base_demand = req.daily_demand_override if req.daily_demand_override is not None else orig_demand
    sim_demand = max(0.1, round(base_demand * (1.0 + req.demand_multiplier_pct / 100.0), 2))
    sim_lt = req.lead_time_days_override if req.lead_time_days_override is not None else lead_time
    sim_safety = req.safety_stock_override if req.safety_stock_override is not None else orig_safety

    simulated = build_metrics(sim_usable, sim_demand, sim_lt, sim_safety, req.expiry_days_shift)

    delta_dos = round(simulated.days_of_stock - original.days_of_stock, 2)
    delta_proc = simulated.recommended_procurement_qty - original.recommended_procurement_qty

    summary = (
        f"Simulated scenario changes Days of Stock from {original.days_of_stock}d ({original.risk_level}) "
        f"to {simulated.days_of_stock}d ({simulated.risk_level}), a {delta_dos:+.1f} day shift. "
        f"30-day procurement requirement changes by {delta_proc:+d} units."
    )

    return SimulationResponse(
        facility_id=inv.facility_id,
        facility_name=inv.facility.facility_name,
        medicine_id=inv.medicine_id,
        medicine_name=inv.medicine.medicine_name,
        original=original,
        simulated=simulated,
        delta_days_of_stock=delta_dos,
        delta_procurement_qty=delta_proc,
        summary=summary,
    )
