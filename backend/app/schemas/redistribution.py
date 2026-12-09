from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


class RedistributionAnalyzeRequest(BaseModel):
    medicine_id: Optional[int] = None
    planning_days: int = Field(ge=7, le=90, default=14)
    weight_transport_cost: float = Field(ge=0.0, default=1.0)
    weight_unmet_demand: float = Field(ge=0.0, default=10.0)
    weight_expiry_saving: float = Field(ge=0.0, default=3.0)


class RedistributionProposalOut(BaseModel):
    id: Optional[int] = None
    source_facility_id: int
    source_facility_name: str
    destination_facility_id: int
    destination_facility_name: str
    medicine_id: int
    medicine_name: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    recommended_quantity: int
    distance_km: float
    estimated_transport_days: float
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int
    receiver_stock_before: int
    receiver_stock_after: int
    expiry_validation: str
    expected_benefit: str
    validation_status: str
    reason: str
    priority: str
    status: str = "pending"


class ProcurementAnalyzeRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    planning_period_days: int = Field(ge=7, le=180, default=30)


class ProcurementRecommendationOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    recommended_quantity: int
    required_by_date: Optional[date] = None
    lead_time_days: int
    urgency: str
    estimated_cost: Optional[float] = None
    explanation: str
    status: str
    created_at: datetime
