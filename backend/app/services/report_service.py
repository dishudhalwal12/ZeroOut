"""Reports, alerts, audit-log, and demo-reset operations (from the reports router)."""

import csv
import io
from collections.abc import Iterator

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.permissions import verify_facility_access
from app.models import Alert, AuditLog, Prediction, Recommendation, Transfer, User
from app.schemas import ReportsSummaryOut
from app.services.expiry_service import get_expiry_overview, invalidate_expiry_cache
from app.services.predictions_service import run_predictions
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps
from app.utils.seed import seed_database

# CSV export column order (stable report contract).
CSV_COLUMNS = [
    "Facility", "Medicine", "Predicted Daily Demand", "Days of Stock", "Predicted Stockout Date",
    "Risk Level", "Model Name", "MAE", "RMSE", "Reorder Point",
]


def escape_csv_cell(value: object) -> object:
    """Neutralise spreadsheet formula injection (CSV injection).

    String cells whose first character would be interpreted as a formula
    by spreadsheet applications are prefixed with a single quote.
    """
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def get_reports_summary(db: Session, facility_id: int | None, limit: int) -> ReportsSummaryOut:
    """Cross-network totals and simulated-data disclosure for the caller's scope."""
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    preds = pred_q.limit(limit).all()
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
    pending_q = db.query(Transfer).filter(Transfer.status == "proposed")
    if facility_id is not None:
        pending_q = pending_q.filter(
            or_(Transfer.source_facility_id == facility_id, Transfer.destination_facility_id == facility_id)
        )
    transfers_pending = pending_q.count()
    proc_q = db.query(Recommendation).filter(Recommendation.recommendation_type == "procurement")
    if facility_id is not None:
        proc_q = proc_q.filter(Recommendation.facility_id == facility_id)
    proc_recs = proc_q.limit(limit).all()
    total_est_proc_cost = round(sum(r.estimated_cost or 0.0 for r in proc_recs), 2)
    return ReportsSummaryOut(
        risk_counts=risk_counts,
        expiry_counts=expiry["counts"],
        expiry_units=expiry["units"],
        transfers_completed=transfers_completed,
        transfers_pending=transfers_pending,
        procurement_recommendations_count=len(proc_recs),
        estimated_total_procurement_cost=total_est_proc_cost,
        is_simulated_data=True,
    )


def iter_prediction_csv_rows(db: Session, facility_id: int | None, limit: int) -> Iterator[str]:
    """Yield the CSV header then one escaped row per prediction (streaming, bounded)."""
    fac_map, med_map = get_facility_and_medicine_maps(db)
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    preds = pred_q.order_by(Prediction.days_of_stock.asc()).limit(limit).all()

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    yield out.getvalue()
    for p in preds:
        out = io.StringIO()
        w = csv.writer(out)
        fac = fac_map[p.facility_id].facility_name if p.facility_id in fac_map else "Unknown"
        med = med_map[p.medicine_id].medicine_name if p.medicine_id in med_map else "Unknown"
        w.writerow([
            escape_csv_cell(fac), escape_csv_cell(med), p.predicted_daily_demand, p.days_of_stock,
            p.predicted_stockout_date or "", escape_csv_cell(p.risk_level), escape_csv_cell(p.model_name),
            p.mae if p.mae is not None else "", p.rmse if p.rmse is not None else "", p.reorder_point,
        ])
        yield out.getvalue()


def list_alerts(db: Session, facility_id: int | None, limit: int) -> list[Alert]:
    """Facility-scoped alerts, unresolved first then newest."""
    q = db.query(Alert)
    if facility_id is not None:
        q = q.filter(Alert.facility_id == facility_id)
    return q.order_by(Alert.is_resolved.asc(), Alert.created_at.desc()).limit(limit).all()


def resolve_alert(db: Session, alert_id: int, current_user: User) -> Alert:
    """Mark an alert resolved in an accessible facility; audited."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    verify_facility_access(current_user, alert.facility_id)
    alert.is_resolved = True
    log_audit(db, current_user.id, "ALERT_RESOLVED", "alert", alert.id, f"Resolved alert: {alert.title}")
    db.commit()
    db.refresh(alert)
    return alert


def list_audit_logs(db: Session) -> list[AuditLog]:
    """Newest audit-log entries (bounded; System/Network Admin gate lives in the router)."""
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(100).all()


def reset_demo_data(db: Session, actor_id: int) -> dict[str, int | str]:
    """Reseed the demo sandbox, refresh predictions, and audit the reset."""
    stats = seed_database(db, force_reset=True)
    run_predictions(db)
    invalidate_expiry_cache()
    log_audit(db, actor_id, "DEMO_RESET", "system", None, "Reset simulated demo dataset to initial seed state.")
    db.commit()
    return stats
