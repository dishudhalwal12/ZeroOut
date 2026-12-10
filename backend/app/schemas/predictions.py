"""Pydantic v2 schemas for prediction run/list/status/compare contracts."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PredictionRunRequest(BaseModel):
    """Optional facility/medicine filters for POST /api/predictions/run."""
    facility_id: int | None = None
    medicine_id: int | None = None


class PredictionOut(BaseModel):
    """Serialized prediction incl. demand/DOS uncertainty bands and drivers."""
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    available_stock: int
    safety_stock: int
    predicted_daily_demand: float
    demand_low: float | None = None
    demand_high: float | None = None
    days_of_stock: float | None = None
    dos_low: float | None = None
    dos_high: float | None = None
    predicted_stockout_date: date | None = None
    stockout_date_earliest: date | None = None
    stockout_date_latest: date | None = None
    risk_level: str
    model_name: str
    mae: float | None = None
    rmse: float | None = None
    reorder_point: float
    confidence_note: str
    contributing_factors: str
    # Real ML feature drivers (RF/GB feature_importances_ or MA lag weights),
    # separate from the rule-based contributing_factors above.
    model_feature_importances: dict[str, float] = Field(default_factory=dict)
    generated_at: datetime


class PredictionJobOut(BaseModel):
    """DB-persisted prediction job (prediction_jobs table)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    facility_id: int | None = None
    medicine_id: int | None = None
    requested_by_user_id: int | None = None
    predictions_count: int
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class PredictionStatusOut(BaseModel):
    """Worker/persisted job status incl. scoped persisted count."""
    is_running: bool
    status: str
    last_error: str | None = None
    last_count: int
    attempts: int
    job_id: str | None = None
    job: PredictionJobOut | None = None
    persisted_predictions: int


class ModelComparisonOut(BaseModel):
    """One candidate model's MAE/RMSE in a comparison."""
    model: str
    mae: float | None = None
    rmse: float | None = None


class PredictionCompareOut(BaseModel):
    """Fresh MA/RF/GB comparison for one prediction's pair."""
    prediction_id: int
    selected_model: str
    history_days: int
    confidence_note: str
    models: list[ModelComparisonOut]
    demand_low: float
    demand_high: float
    model_feature_importances: dict[str, float] = Field(default_factory=dict)
