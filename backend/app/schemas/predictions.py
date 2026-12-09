from datetime import date, datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field


class PredictionRunRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None


class PredictionRunAccepted(BaseModel):
    job_id: str
    status: str = "running"
    sync: bool = False


class PredictionOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    available_stock: int
    safety_stock: int
    predicted_daily_demand: float
    demand_low: Optional[float] = None
    demand_high: Optional[float] = None
    days_of_stock: Optional[float] = None
    dos_low: Optional[float] = None
    dos_high: Optional[float] = None
    predicted_stockout_date: Optional[date] = None
    stockout_date_earliest: Optional[date] = None
    stockout_date_latest: Optional[date] = None
    risk_level: str
    model_name: str
    mae: Optional[float] = None
    rmse: Optional[float] = None
    reorder_point: float
    confidence_note: str
    contributing_factors: str
    # Real ML feature drivers (RF/GB feature_importances_ or MA lag weights),
    # separate from the rule-based contributing_factors above.
    model_feature_importances: Dict[str, float] = Field(default_factory=dict)
    generated_at: datetime
