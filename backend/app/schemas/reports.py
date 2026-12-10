from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    facility_id: int | None = None
    medicine_id: int | None = None
    alert_type: str
    severity: str
    title: str
    message: str
    is_resolved: bool
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int | None = None
    action: str
    entity_type: str
    entity_id: int | None = None
    description: str
    timestamp: datetime


class ReportsSummaryOut(BaseModel):
    risk_counts: dict[str, int]
    expiry_counts: dict[str, int]
    expiry_units: dict[str, int]
    transfers_completed: int
    transfers_pending: int
    procurement_recommendations_count: int
    estimated_total_procurement_cost: float
    is_simulated_data: bool


class DemoResetOut(BaseModel):
    message: str
    stats: dict[str, int | str]
