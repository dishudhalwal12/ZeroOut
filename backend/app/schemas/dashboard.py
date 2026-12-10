from typing import Dict, List

from pydantic import BaseModel

from app.schemas.reports import AlertOut, AuditLogOut


class DashboardSummaryOut(BaseModel):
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
    expiry_breakdown: Dict[str, int]
    predictions_warmup_status: str
    is_simulated_data: bool


class RiskDistributionOut(BaseModel):
    risk_level: str
    count: int


class ConsumptionTrendOut(BaseModel):
    date: str
    quantity_consumed: int


class FacilityComparisonOut(BaseModel):
    facility_id: int
    facility_code: str
    facility_name: str
    total_units: int


class DashboardActivityOut(BaseModel):
    recent_alerts: List[AlertOut]
    recent_audit_logs: List[AuditLogOut]
