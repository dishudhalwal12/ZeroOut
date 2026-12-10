"""Prediction read queries: list/status/get/compare (from predictions_service)."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ml.forecasting import forecast_daily_demand
from app.models import ConsumptionHistory, Prediction, PredictionJob
from app.schemas import ModelComparisonOut, PredictionCompareOut, PredictionJobOut, PredictionStatusOut
from app.services.prediction_jobs_service import reconcile_job


def list_predictions(
    db: Session,
    facility_id: int | None,
    medicine_id: int | None,
    risk_level: str | None,
    limit: int,
    offset: int,
) -> list[Prediction]:
    """Persisted predictions in scope, lowest days-of-stock first (bounded)."""
    q = db.query(Prediction)
    if facility_id is not None:
        q = q.filter(Prediction.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Prediction.medicine_id == medicine_id)
    if risk_level:
        q = q.filter(Prediction.risk_level == risk_level)
    return q.order_by(Prediction.days_of_stock.asc()).offset(offset).limit(limit).all()


def get_prediction(db: Session, prediction_id: int) -> Prediction | None:
    """Fetch one persisted prediction by id (None when missing)."""
    return db.query(Prediction).filter(Prediction.id == prediction_id).first()


def get_prediction_status(
    db: Session, facility_id: int | None, job_id: str | None
) -> PredictionStatusOut:
    """Persisted job status + scoped persisted count (latest job when job_id omitted)."""
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    persisted = pred_q.count()

    row: PredictionJob | None = None
    if job_id is not None:
        try:
            job_pk = int(job_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=404, detail="Prediction job not found") from None
        row = db.get(PredictionJob, job_pk)
        if row is None:
            raise HTTPException(status_code=404, detail="Prediction job not found")
        if facility_id is not None and row.facility_id != facility_id:
            # A facility-scoped caller may not inspect another facility's
            # (or a network-wide) job.
            raise HTTPException(status_code=403, detail="Access denied for the requested job")
        row = reconcile_job(db, row)
    else:
        latest_q = db.query(PredictionJob)
        if facility_id is not None:
            latest_q = latest_q.filter(PredictionJob.facility_id == facility_id)
        latest = latest_q.order_by(PredictionJob.id.desc()).first()
        if latest is not None:
            row = reconcile_job(db, latest)

    if row is None:
        return PredictionStatusOut(
            is_running=False,
            status="idle",
            last_error=None,
            last_count=persisted if facility_id is not None else 0,
            attempts=0,
            job_id=None,
            job=None,
            persisted_predictions=persisted,
        )
    is_running = row.status in ("queued", "running")
    return PredictionStatusOut(
        is_running=is_running,
        status=row.status,
        last_error=row.error_message,
        last_count=persisted if facility_id is not None else row.predictions_count,
        attempts=1 if row.started_at is not None else 0,
        job_id=str(row.id),
        job=PredictionJobOut.model_validate(row),
        persisted_predictions=persisted,
    )


def compare_prediction_models(db: Session, prediction: Prediction) -> PredictionCompareOut:
    """Fresh MA/RF/GB comparison over the prediction pair's full history."""
    rows = (
        db.query(
            ConsumptionHistory.quantity_consumed,
            ConsumptionHistory.consumption_date,
            ConsumptionHistory.stockout_censored,
        )
        .filter(
            ConsumptionHistory.facility_id == prediction.facility_id,
            ConsumptionHistory.medicine_id == prediction.medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.asc())
        .all()
    )
    forecast = forecast_daily_demand(
        [r[0] for r in rows],
        medicine_id=prediction.medicine_id,
        facility_id=prediction.facility_id,
        end_date=rows[-1][1] if rows else None,
        censored=[bool(r[2]) for r in rows],
    )
    return PredictionCompareOut(
        prediction_id=prediction.id,
        selected_model=forecast.model_name,
        history_days=len(rows),
        confidence_note=forecast.confidence_note,
        models=[
            ModelComparisonOut(model=m["model"], mae=m["mae"], rmse=m["rmse"])
            for m in forecast.model_comparison
        ],
        demand_low=forecast.demand_low,
        demand_high=forecast.demand_high,
        model_feature_importances=forecast.model_feature_importances,
    )
