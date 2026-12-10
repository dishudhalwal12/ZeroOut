from datetime import date

from pydantic import BaseModel, Field


class SimulationRequest(BaseModel):
    facility_id: int
    medicine_id: int
    current_inventory_override: int | None = Field(default=None, ge=0)
    daily_demand_override: float | None = Field(default=None, gt=0.0)
    demand_multiplier_pct: float = Field(default=0.0, ge=-90.0, le=500.0)
    lead_time_days_override: int | None = Field(default=None, ge=1, le=180)
    safety_stock_override: int | None = Field(default=None, ge=0)
    expiry_days_shift: int = Field(default=0, ge=-365, le=365)


class SimulationMetrics(BaseModel):
    usable_stock: int
    daily_demand: float
    days_of_stock: float | None = None
    demand_source: str = "prediction"
    predicted_stockout_date: date | None = None
    risk_level: str
    reorder_point: float
    recommended_procurement_qty: int
    redistribution_possible: bool
    suggested_transfer_qty: int
    suggested_donor_facility: str | None = None
    expiring_within_30d_qty: int


class SimulationResponse(BaseModel):
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    original: SimulationMetrics
    simulated: SimulationMetrics
    delta_days_of_stock: float | None = None
    delta_procurement_qty: int
    summary: str
