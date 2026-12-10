"""Pydantic v2 schemas for dashboard KPI/trend/comparison responses."""


from pydantic import BaseModel

from app.schemas.reports import AlertOut, AuditLogOut


class DashboardSummaryOut(BaseModel):
    """Headline network KPIs for the dashboard summary cards."""
    total_facilities: int
    total_medicines: int
    total_inventory_units: int
    critical_stockout_risks: int
    approaching_expiry_batches: int
    facilities_with_surplus: int
    pending_redistribution_proposals: int
    pending_procurement_recommendations: int
    transfers_completed: int
    estimated_shortages_preventable: int
    expiry_breakdown: dict[str, int]
    predictions_warmup_status: str
    is_simulated_data: bool


class RiskDistributionOut(BaseModel):
    """Prediction count for one risk tier."""
    risk_level: str
    count: int


class ConsumptionTrendOut(BaseModel):
    """Total consumption on one day of the trend window."""
    date: str
    quantity_consumed: int


class FacilityComparisonOut(BaseModel):
    """One facility's stock/risk comparison row."""
    facility_id: int
    facility_code: str
    facility_name: str
    total_units: int


class DashboardActivityOut(BaseModel):
    """Recent alerts/activity feed for the dashboard."""
    recent_alerts: list[AlertOut]
    recent_audit_logs: list[AuditLogOut]
