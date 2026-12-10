"""
Reports, alerts, audit-log, and demo-reset endpoints.

Thin HTTP layer: role gates + facility scoping only; queries live in
report_service. CSV export streams rows (StreamingResponse) with
formula-injection escaping; demo reset is production-blocked unless
ALLOW_DEMO_SEED=true.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import Limit100, Limit2000
from app.core.config import get_settings
from app.core.permissions import (
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
)
from app.core.security import limiter
from app.database.session import get_db
from app.models import Alert, AuditLog, User
from app.schemas import AlertOut, AuditLogOut, DemoResetOut, ReportsSummaryOut
from app.services import report_service
from app.services.report_service import escape_csv_cell as escape_csv_cell
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api", tags=["Reports, Alerts & Admin"])


@router.get("/reports/summary", response_model=ReportsSummaryOut)
def reports_summary(
    limit: Limit2000 = 2000,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportsSummaryOut:
    """GET /api/reports/summary: cross-network totals and simulated-data disclosure for the caller's scope."""
    return report_service.get_reports_summary(db, resolve_facility_scope(current_user, None), limit)


@router.get("/reports/export")
def export_predictions_csv(
    limit: Limit2000 = 2000,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """GET /api/reports/export: streamed CSV of predictions (bounded) with formula-injection escaping."""
    facility_id = resolve_facility_scope(current_user, None)
    return StreamingResponse(
        report_service.iter_prediction_csv_rows(db, facility_id, limit),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=zeroout_intelligence_report.csv"},
    )


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    limit: Limit100 = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Alert]:
    """GET /api/alerts: facility-scoped bounded alert list, optionally unresolved-only."""
    return report_service.list_alerts(db, resolve_facility_scope(current_user, None), limit)


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Alert:
    """POST /api/alerts/{id}/resolve: mark an alert resolved in an accessible facility."""
    return report_service.resolve_alert(db, alert_id, current_user)


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> list[AuditLog]:
    """GET /api/audit-logs (System/Network Admin): bounded append-only audit trail."""
    return report_service.list_audit_logs(db)


@router.post("/admin/reset-demo", response_model=DemoResetOut)
@limiter.limit("3/minute")
def reset_demo_data(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> DemoResetOut:
    """
    POST /api/admin/reset-demo (3/min, System Admin): reseed the demo sandbox;
    blocked in production unless ALLOW_DEMO_SEED.
    """
    settings = get_settings()
    if settings.ENVIRONMENT == "production" and not settings.allow_demo_seed:
        raise HTTPException(status_code=403, detail="Forbidden")
    try:
        stats = report_service.reset_demo_data(db, current_user.id)
    except Exception:
        db.rollback()
        raise
    return DemoResetOut(message="Simulated demo dataset reset successfully", stats=stats)
