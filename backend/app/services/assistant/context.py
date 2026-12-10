"""Assistant context gathering from live database records."""

from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.models import Facility, Inventory, Medicine, Prediction, PurchaseOrder, Recommendation
from app.schemas.assistant import (
    AssistantContext,
    CriticalShortageInfo,
    ExpiringBatchInfo,
    IncomingOrderInfo,
    PendingProcurementInfo,
    PendingRedistributionInfo,
    SurgeInfo,
)
from app.services._common import get_average_lead_time, get_usable_stock
from app.services.expiry_service import get_expiry_overview
from app.services.predictions_service import run_predictions
from app.utils.queries import get_facility_and_medicine_maps


def supply_chain_action(risk_level: str) -> str:
    """Deterministic supply-chain action that reduces risk for a shortage."""
    if risk_level == "Critical":
        return (
            "Trigger emergency redistribution from the nearest surplus facility; if no donor "
            "passes the expiry and transport checks, approve expedited procurement immediately."
        )
    if risk_level == "High":
        return (
            "Run redistribution analysis for this medicine and pre-approve a safety-stock "
            "procurement buffer before stock reaches the reorder point."
        )
    if risk_level == "Medium":
        return (
            "Keep the medicine under weekly review and place a routine purchase order sized to "
            "the planning period plus safety stock."
        )
    return "No action required; coverage is above the reorder point."


def _gather_context(db: Session, facility_id: int | None = None) -> AssistantContext:
    """
    Assemble the grounded AssistantContext from live DB evidence.

    Runs predictions first when none exist; collects critical shortages,
    expiring batches (FEFO overview), pending redistribution/procurement,
    incoming POs, affected facilities, and a real +30% surge projection
    scoped to facility_id when given (network-wide otherwise).
    """
    if db.query(Prediction).count() == 0:
        run_predictions(db, facility_id=facility_id)

    pred_q = db.query(Prediction).join(Facility).join(Medicine)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)

    critical_preds = (
        pred_q.filter(Prediction.risk_level.in_(["Critical", "High"]))
        .order_by(Prediction.days_of_stock.asc())
        .limit(8)
        .all()
    )

    expiry_info = get_expiry_overview(db, facility_id=facility_id)
    expiring_soon = [
        b for b in expiry_info["at_risk_batches"] if b["days_remaining"] > 0
    ][:6]

    redist_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "redistribution",
        Recommendation.status == "pending",
    )
    proc_q = db.query(Recommendation).filter(
        Recommendation.recommendation_type == "procurement",
        Recommendation.status == "pending",
    )
    if facility_id is not None:
        # Scoped users (and the Gemini prompt built from this context) must
        # never see other facilities' pending recommendations.
        redist_q = redist_q.filter(
            or_(Recommendation.facility_id == facility_id, Recommendation.source_facility_id == facility_id)
        )
        proc_q = proc_q.filter(Recommendation.facility_id == facility_id)
    redist_recs = redist_q.limit(6).all()
    proc_recs = proc_q.limit(6).all()

    fac_map, med_map = get_facility_and_medicine_maps(db)

    # Enrich each critical shortage with usable stock, confirmed incoming POs and a
    # real +30% surge projection (evaluate_stockout credits incoming deliveries),
    # so the deterministic surge answer never relies on a back-of-envelope ratio.
    ref_date = date.today()
    lead_time = get_average_lead_time(db)
    critical_shortages: list[CriticalShortageInfo] = []
    for p in critical_preds:
        med = med_map.get(p.medicine_id)
        inv = (
            db.query(Inventory)
            .filter(Inventory.facility_id == p.facility_id, Inventory.medicine_id == p.medicine_id)
            .first()
        )
        usable = get_usable_stock(db, inv, ref_date) if inv else 0
        incoming = [
            IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity)
            for po in db.query(PurchaseOrder)
            .filter(
                PurchaseOrder.facility_id == p.facility_id,
                PurchaseOrder.medicine_id == p.medicine_id,
                PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
                PurchaseOrder.expected_delivery_date >= ref_date,
            )
            .all()
        ]
        surge = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=round(p.predicted_daily_demand * 1.3, 2),
            lead_time_days=lead_time,
            safety_stock=med.minimum_safety_stock if med else 0,
            ref_date=ref_date,
            criticality=med.criticality if med else "Essential",
            incoming_orders=incoming,
        )
        critical_shortages.append(
            CriticalShortageInfo(
                facility=p.facility_id,
                facility_name=fac_map[p.facility_id].facility_name if p.facility_id in fac_map else "Unknown",
                medicine_name=med.medicine_name if med else "Unknown",
                daily_demand=p.predicted_daily_demand,
                days_of_stock=p.days_of_stock,
                risk_level=p.risk_level,
                stockout_date=str(p.predicted_stockout_date) if p.predicted_stockout_date else None,
                contributing_factors=p.contributing_factors
                or "Risk derived from projected demand against usable stock and supplier lead time.",
                recommended_action=supply_chain_action(p.risk_level),
                usable_stock=usable,
                incoming_orders=[
                    IncomingOrderInfo(delivery_date=str(o.delivery_date), quantity=o.quantity) for o in incoming
                ],
                surge_30=SurgeInfo(
                    daily_demand=surge.average_daily_demand,
                    days_of_stock=surge.days_of_stock,
                    predicted_stockout_date=str(surge.predicted_stockout_date)
                    if surge.predicted_stockout_date
                    else None,
                    risk_level=surge.risk_level,
                ),
            )
        )

    return AssistantContext(
        critical_shortages=critical_shortages,
        affected_facilities=sorted(
            {
                fac_map[p.facility_id].facility_name
                for p in critical_preds
                if p.facility_id in fac_map
            }
        ),
        expiring_batches=[
            ExpiringBatchInfo(
                batch_number=b["batch_number"],
                facility_name=b["facility_name"],
                medicine_name=b["medicine_name"],
                quantity=b["quantity"],
                days_remaining=b["days_remaining"],
                quantity_at_risk=b["quantity_at_risk"],
                recommended_action=b["recommended_action"],
                action_rationale=b["action_rationale"],
            )
            for b in expiring_soon
        ],
        pending_redistributions=[
            PendingRedistributionInfo(
                quantity=r.recommended_quantity,
                priority=r.priority,
                explanation=r.explanation,
                facility_id=r.facility_id,
                facility_name=fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                source_facility_id=r.source_facility_id,
                source_facility_name=(
                    fac_map[r.source_facility_id].facility_name if r.source_facility_id in fac_map else None
                ),
                medicine_name=med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
            )
            for r in redist_recs
        ],
        pending_procurements=[
            PendingProcurementInfo(
                facility_id=r.facility_id,
                facility_name=fac_map[r.facility_id].facility_name if r.facility_id in fac_map else "Unknown",
                medicine_id=r.medicine_id,
                medicine_name=med_map[r.medicine_id].medicine_name if r.medicine_id in med_map else "Unknown",
                quantity=r.recommended_quantity,
                estimated_cost=r.estimated_cost,
                explanation=r.explanation,
            )
            for r in proc_recs
        ],
    )


