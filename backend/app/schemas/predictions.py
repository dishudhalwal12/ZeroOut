from datetime import date, datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PredictionRunRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None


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


class PredictionJobOut(BaseModel):
    """DB-persisted prediction job (prediction_jobs table)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    requested_by_user_id: Optional[int] = None
    predictions_count: int
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class PredictionStatusOut(BaseModel):
    is_running: bool
    status: str
    last_error: Optional[str] = None
    last_count: int
    attempts: int
    job_id: Optional[str] = None
    job: Optional[PredictionJobOut] = None
    persisted_predictions: int


class ModelComparisonOut(BaseModel):
    model: str
    mae: Optional[float] = None
    rmse: Optional[float] = None


class PredictionCompareOut(BaseModel):
    prediction_id: int
    selected_model: str
    history_days: int
    confidence_note: str
    models: List[ModelComparisonOut]
    demand_low: float
    demand_high: float
    model_feature_importances: Dict[str, float] = Field(default_factory=dict)
