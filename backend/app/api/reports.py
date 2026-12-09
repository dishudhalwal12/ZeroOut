import csv
import io
from typing import List

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from fastapi import HTTPException
from sqlalchemy import or_

from app.core.permissions import (
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.core.security import limiter
from app.database.session import get_db
from app.models import Alert, AuditLog, Prediction, Recommendation, Transfer, User
from app.schemas import AlertOut, AuditLogOut
from app.services.intelligence_service import (
    get_expiry_overview,
    invalidate_expiry_cache,
    run_predictions,
)
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps, resolve_facility_scope
from app.utils.seed import seed_database

router = APIRouter(tags=["Reports, Alerts & Admin"])


@router.get("/api/reports/summary")
def reports_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    facility_id = resolve_facility_scope(current_user, None)
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    preds = pred_q.all()
    risk_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for p in preds:
        risk_counts[p.risk_level] = risk_counts.get(p.risk_level, 0) + 1

    expiry = get_expiry_overview(db, facility_id=facility_id)
    transfer_q = db.query(Transfer)
    if facility_id is not None:
        transfer_q = transfer_q.filter(
            or_(Transfer.source_facility_id == facility_id, Transfer.destination_facility_id == facility_id)
        )
    transfers_completed = transfer_q.filter(Transfer.status == "completed").count()
    transfers_pending = db.query(Transfer).filter(Transfer.status == "proposed")
    if facility_id is not None:
        transfers_pending = transfers_pending.filter(
            or_(Transfer.source_facility_id == facility_id, Transfer.destination_facility_id == facility_id)
        )
    transfers_pending = transfers_pending.count()
    proc_q = db.query(Recommendation).filter(Recommendation.recommendation_type == "procurement")
    if facility_id is not None:
        proc_q = proc_q.filter(Recommendation.facility_id == facility_id)
    proc_recs = proc_q.all()
    total_est_proc_cost = round(sum(r.estimated_cost or 0.0 for r in proc_recs), 2)

    return {
        "risk_counts": risk_counts,
        "expiry_counts": expiry["counts"],
        "expiry_units": expiry["units"],
        "transfers_completed": transfers_completed,
        "transfers_pending": transfers_pending,
        "procurement_recommendations_count": len(proc_recs),
        "estimated_total_procurement_cost": total_est_proc_cost,
        "is_simulated_data": True,
    }


@router.get("/api/reports/export")
def export_predictions_csv(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    facility_id = resolve_facility_scope(current_user, None)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Facility",
            "Medicine",
            "Predicted Daily Demand",
            "Days of Stock",
            "Predicted Stockout Date",
            "Risk Level",
            "Model Name",
            "MAE",
            "RMSE",
            "Reorder Point",
        ]
    )
    fac_map, med_map = get_facility_and_medicine_maps(db)
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    preds = pred_q.order_by(Prediction.days_of_stock.asc()).all()
    for p in preds:
        fac = fac_map[p.facility_id].facility_name if p.facility_id in fac_map else "Unknown"
        med = med_map[p.medicine_id].medicine_name if p.medicine_id in med_map else "Unknown"
        writer.writerow(
            [
                fac,
                med,
                p.predicted_daily_demand,
                p.days_of_stock,
                p.predicted_stockout_date or "",
                p.risk_level,
                p.model_name,
                p.mae if p.mae is not None else "",
                p.rmse if p.rmse is not None else "",
                p.reorder_point,
            ]
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=zeroout_intelligence_report.csv"},
    )


@router.get("/api/alerts", response_model=List[AlertOut])
def list_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    facility_id = resolve_facility_scope(current_user, None)
    q = db.query(Alert)
    if facility_id is not None:
        q = q.filter(Alert.facility_id == facility_id)
    return q.order_by(Alert.is_resolved.asc(), Alert.created_at.desc()).limit(100).all()


@router.post("/api/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    verify_facility_access(current_user, alert.facility_id)
    alert.is_resolved = True
    log_audit(db, current_user.id, "ALERT_RESOLVED", "alert", alert.id, f"Resolved alert: {alert.title}")
    db.commit()
    db.refresh(alert)
    return alert


@router.get("/api/audit-logs", response_model=List[AuditLogOut])
def list_audit_logs(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
):
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(100).all()


@router.post("/api/admin/reset-demo")
@limiter.limit("3/minute")
def reset_demo_data(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
):
    stats = seed_database(db, force_reset=True)
    run_predictions(db)
    invalidate_expiry_cache()
    log_audit(db, current_user.id, "DEMO_RESET", "system", None, "Reset simulated demo dataset to initial seed state.")
    db.commit()
    return {"message": "Simulated demo dataset reset successfully", "stats": stats}
