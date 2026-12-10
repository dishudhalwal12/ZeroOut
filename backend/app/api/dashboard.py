"""
Dashboard aggregation endpoints (prefix /api/dashboard).

Read-only network KPIs, risk distribution, consumption trends,
facility comparison, and recent activity, all resolved through the
caller's facility scope before querying.
"""

import os
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_NETWORK_ADMIN, ROLE_SYSTEM_ADMIN, get_current_user
from app.database.session import get_db
from app.models import (
    Alert,
    AuditLog,
    ConsumptionHistory,
    Facility,
    Inventory,
    Medicine,
    Prediction,
    PredictionJob,
    Recommendation,
    Transfer,
    User,
)
from app.schemas import (
    AlertOut,
    AuditLogOut,
    ConsumptionTrendOut,
    DashboardActivityOut,
    DashboardSummaryOut,
    FacilityComparisonOut,
    RiskDistributionOut,
)
from app.services.intelligence_service import get_expiry_overview
from app.services.prediction_worker import prediction_worker
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def dashboard_summary(
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardSummaryOut:
    """GET /api/dashboard/summary: network KPIs for the caller's facility scope."""
    facility_id = resolve_facility_scope(current_user, facility_id)

    if db.query(Prediction).count() == 0 and os.getenv("VERCEL") != "1":
        # Persistent runtimes warm via the background thread; serverless
        # instances must never spawn it (frozen after invocation).
        prediction_worker.trigger()

    fac_q = db.query(Facility).filter(Facility.is_active.is_(True))
    if facility_id is not None:
        fac_q = fac_q.filter(Facility.id == facility_id)
    total_facilities = fac_q.count()

    total_medicines = db.query(Medicine).filter(Medicine.is_active.is_(True)).count()

    inv_q = db.query(func.coalesce(func.sum(Inventory.total_quantity), 0))
    if facility_id is not None:
        inv_q = inv_q.filter(Inventory.facility_id == facility_id)
    total_inventory_units = int(inv_q.scalar() or 0)

    pred_q = db.query(Prediction.risk_level, func.count(Prediction.id))
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    risk_counts = {risk: cnt for risk, cnt in pred_q.group_by(Prediction.risk_level).all()}
    critical_stockout_count = int(risk_counts.get("Critical", 0) + risk_counts.get("High", 0))

    expiry_info = get_expiry_overview(db, facility_id=facility_id)
    approaching_expiry_count = (
        expiry_info["counts"]["Critical"]
        + expiry_info["counts"]["Approaching Expiry"]
        + expiry_info["counts"]["Expired"]
    )

    # Facilities with surplus (> safety_stock * 1.5 on at least one medicine)
    surplus_q = (
        db.query(func.count(func.distinct(Inventory.facility_id)))
        .join(Medicine)
        .filter((Inventory.total_quantity - Inventory.reserved_quantity) > (Medicine.minimum_safety_stock * 1.5))
    )
    if facility_id is not None:
        surplus_q = surplus_q.filter(Inventory.facility_id == facility_id)
    facilities_with_surplus = int(surplus_q.scalar() or 0)

    pending_q = db.query(Recommendation.recommendation_type, func.count(Recommendation.id)).filter(
        Recommendation.status == "pending",
        Recommendation.recommendation_type.in_(["redistribution", "procurement"]),
    )
    if facility_id is not None:
        pending_q = pending_q.filter(Recommendation.facility_id == facility_id)
    pending_counts = {rtype: cnt for rtype, cnt in pending_q.group_by(Recommendation.recommendation_type).all()}
    pending_redistribution_count = int(pending_counts.get("redistribution", 0))
    pending_procurement_count = int(pending_counts.get("procurement", 0))

    transfer_q = db.query(Transfer.status, func.count(Transfer.id))
    if facility_id is not None:
        transfer_q = transfer_q.filter(
            (Transfer.source_facility_id == facility_id) | (Transfer.destination_facility_id == facility_id)
        )
    transfer_counts = {status: cnt for status, cnt in transfer_q.group_by(Transfer.status).all()}
    completed_transfers_count = int(transfer_counts.get("completed", 0))

    latest_job = db.query(PredictionJob).order_by(PredictionJob.id.desc()).first()
    warmup_status = latest_job.status if latest_job is not None else prediction_worker.get_status()["status"]
    return DashboardSummaryOut(
        total_facilities=total_facilities,
        total_medicines=total_medicines,
        total_inventory_units=total_inventory_units,
        critical_stockout_risks=critical_stockout_count,
        approaching_expiry_batches=approaching_expiry_count,
        facilities_with_surplus=facilities_with_surplus,
        pending_redistribution_proposals=pending_redistribution_count,
        pending_procurement_recommendations=pending_procurement_count,
        transfers_completed=completed_transfers_count,
        # Shortages addressable right now = pending redistribution proposals only.
        # Completed transfers are reported separately (transfers_completed) and
        # are never conflated into this forward-looking metric.
        estimated_shortages_preventable=pending_redistribution_count,
        expiry_breakdown=expiry_info["counts"],
        predictions_warmup_status=warmup_status,
        is_simulated_data=True,
    )


@router.get("/risk-distribution", response_model=list[RiskDistributionOut])
def risk_distribution(
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RiskDistributionOut]:
    """GET /api/dashboard/risk-distribution: prediction counts per risk tier in scope."""
    facility_id = resolve_facility_scope(current_user, facility_id)

    q = db.query(Prediction.risk_level, func.count(Prediction.id))
    if facility_id is not None:
        q = q.filter(Prediction.facility_id == facility_id)
    rows = q.group_by(Prediction.risk_level).all()
    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for risk, cnt in rows:
        counts[risk] = cnt
    return [RiskDistributionOut(risk_level=k, count=v) for k, v in counts.items()]


@router.get("/consumption-trends", response_model=list[ConsumptionTrendOut])
def consumption_trends(
    days: int = Query(default=30, ge=7, le=180),
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConsumptionTrendOut]:
    """GET /api/dashboard/consumption-trends: daily consumption totals over a bounded day window (7-180)."""
    facility_id = resolve_facility_scope(current_user, facility_id)

    start_date = date.today() - timedelta(days=days)
    q = db.query(
        ConsumptionHistory.consumption_date,
        func.sum(ConsumptionHistory.quantity_consumed),
    ).filter(ConsumptionHistory.consumption_date >= start_date)
    if facility_id is not None:
        q = q.filter(ConsumptionHistory.facility_id == facility_id)
    rows = q.group_by(ConsumptionHistory.consumption_date).order_by(ConsumptionHistory.consumption_date.asc()).all()
    return [ConsumptionTrendOut(date=str(d), quantity_consumed=int(qty or 0)) for d, qty in rows]


@router.get("/facility-comparison", response_model=list[FacilityComparisonOut])
def facility_comparison(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FacilityComparisonOut]:
    """GET /api/dashboard/facility-comparison: per-facility stock/risk comparison for network-wide callers."""
    facility_id = resolve_facility_scope(current_user, None)
    fac_q = (
        db.query(
            Facility.id,
            Facility.facility_code,
            Facility.facility_name,
            func.coalesce(func.sum(Inventory.total_quantity), 0).label("total_units"),
        )
        .outerjoin(Inventory, Facility.id == Inventory.facility_id)
        .filter(Facility.is_active.is_(True))
    )
    if facility_id is not None:
        fac_q = fac_q.filter(Facility.id == facility_id)
    rows = (
        fac_q
        .group_by(Facility.id, Facility.facility_code, Facility.facility_name)
        .order_by(Facility.id.asc())
        .all()
    )
    return [
        FacilityComparisonOut(
            facility_id=r.id,
            facility_code=r.facility_code,
            facility_name=r.facility_name,
            total_units=int(r.total_units or 0),
        )
        for r in rows
    ]


@router.get("/activity", response_model=DashboardActivityOut)
def recent_activity(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardActivityOut:
    """GET /api/dashboard/activity: recent alerts and audit activity in scope."""
    facility_id = resolve_facility_scope(current_user, None)
    alert_q = db.query(Alert)
    audit_q = db.query(AuditLog)
    if facility_id is not None:
        alert_q = alert_q.filter(Alert.facility_id == facility_id)
        facility_user_ids = db.query(User.id).filter(User.facility_id == facility_id)
        audit_q = audit_q.filter(AuditLog.user_id.in_(facility_user_ids))
    alerts = alert_q.order_by(Alert.created_at.desc()).limit(6).all()
    # Audit-log items are System/Network Admin only (matching /api/audit-logs);
    # facility-scoped and other roles receive facility-scoped alerts only.
    if current_user.role in (ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN):
        audits = audit_q.order_by(AuditLog.timestamp.desc()).limit(8).all()
    else:
        audits = []
    return DashboardActivityOut(
        recent_alerts=[AlertOut.model_validate(a) for a in alerts],
        recent_audit_logs=[AuditLogOut.model_validate(log) for log in audits],
    )
