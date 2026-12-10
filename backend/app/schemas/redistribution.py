"""Pydantic v2 schemas for redistribution analysis requests and proposals (finite weights)."""

from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator


class RedistributionAnalyzeRequest(BaseModel):
    """Optimizer inputs: optional medicine filter, planning days, finite weights."""
    medicine_id: int | None = None
    planning_days: int = Field(ge=7, le=90, default=14)
    weight_transport_cost: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=1.0)
    weight_unmet_demand: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=10.0)
    weight_expiry_saving: float = Field(ge=0.0, le=1000.0, allow_inf_nan=False, default=3.0)

    @model_validator(mode="after")
    def _weights_must_be_finite(self) -> "RedistributionAnalyzeRequest":
        """Reject non-finite optimizer weights (NaN/inf) before they reach the solver."""
        import math

        for name in ("weight_transport_cost", "weight_unmet_demand", "weight_expiry_saving"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        return self


class RedistributionProposalOut(BaseModel):
    """One validated redistribution proposal with before-after stock and benefit."""
    id: int | None = None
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
    """Procurement analysis filters (facility/medicine/planning period)."""
    facility_id: int | None = None
    medicine_id: int | None = None
    planning_period_days: int = Field(ge=7, le=180, default=30)


class ProcurementRecommendationOut(BaseModel):
    """Serialized procurement recommendation with linked-PO information."""
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    recommended_quantity: int
    required_by_date: date | None = None
    lead_time_days: int
    urgency: str
    estimated_cost: float | None = None
    explanation: str
    status: str
    purchase_order_id: int | None = None
    supplier_id: int | None = None
    created_at: datetime


class ProcurementApproveRequest(BaseModel):
    """Optional supplier override when approving a recommendation."""
    supplier_id: int | None = None
