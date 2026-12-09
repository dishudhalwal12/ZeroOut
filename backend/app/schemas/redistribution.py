from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class RedistributionAnalyzeRequest(BaseModel):
    medicine_id: Optional[int] = None
    planning_days: int = Field(ge=7, le=90, default=14)
    weight_transport_cost: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=1.0)
    weight_unmet_demand: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=10.0)
    weight_expiry_saving: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=3.0)

    @model_validator(mode="after")
    def _weights_must_be_finite(self) -> "RedistributionAnalyzeRequest":
        import math

        for name in ("weight_transport_cost", "weight_unmet_demand", "weight_expiry_saving"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        return self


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
    demand_source: str = "prediction"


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
    purchase_order_id: Optional[int] = None
    supplier_id: Optional[int] = None
    created_at: datetime


class ProcurementApproveRequest(BaseModel):
    supplier_id: Optional[int] = None
