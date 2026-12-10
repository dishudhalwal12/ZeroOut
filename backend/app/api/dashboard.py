"""
Dashboard aggregation endpoints (prefix /api/dashboard).

Thin HTTP layer: facility-scope resolution only; aggregations live in
dashboard_service.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas import (
    ConsumptionTrendOut,
    DashboardActivityOut,
    DashboardSummaryOut,
    FacilityComparisonOut,
    RiskDistributionOut,
)
from app.services import dashboard_service
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def dashboard_summary(
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardSummaryOut:
    """GET /api/dashboard/summary: network KPIs for the caller's facility scope."""
    return dashboard_service.get_dashboard_summary(db, resolve_facility_scope(current_user, facility_id))


@router.get("/risk-distribution", response_model=list[RiskDistributionOut])
def risk_distribution(
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RiskDistributionOut]:
    """GET /api/dashboard/risk-distribution: prediction counts per risk tier in scope."""
    return dashboard_service.get_risk_distribution(db, resolve_facility_scope(current_user, facility_id))


@router.get("/consumption-trends", response_model=list[ConsumptionTrendOut])
def consumption_trends(
    days: int = Query(default=30, ge=7, le=180),
    facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConsumptionTrendOut]:
    """GET /api/dashboard/consumption-trends: daily consumption totals over a bounded day window (7-180)."""
    return dashboard_service.get_consumption_trends(db, resolve_facility_scope(current_user, facility_id), days)


@router.get("/facility-comparison", response_model=list[FacilityComparisonOut])
def facility_comparison(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FacilityComparisonOut]:
    """GET /api/dashboard/facility-comparison: per-facility stock/risk comparison for network-wide callers."""
    return dashboard_service.get_facility_comparison(db, resolve_facility_scope(current_user, None))


@router.get("/activity", response_model=DashboardActivityOut)
def recent_activity(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardActivityOut:
    """GET /api/dashboard/activity: recent alerts and audit activity in scope."""
    return dashboard_service.get_recent_activity(db, resolve_facility_scope(current_user, None), current_user)
