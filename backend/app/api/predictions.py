"""
Stockout prediction endpoints (prefix /api/predictions).

POST /run persists a prediction_jobs row first (202 queued locally,
200 completed inline on Vercel); GET endpoints serve persisted
predictions and job status scoped to the caller. Serialization and
job-outcome persistence live in predictions_helpers.
"""

import logging
import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.predictions_helpers import (
    _parse_feature_importances as _parse_feature_importances,
)
from app.api.predictions_helpers import (
    _serialize_prediction,
    _serialize_predictions,
    persist_job_outcome,
)
from app.core.permissions import get_current_user, verify_facility_access
from app.core.security import limiter
from app.database.session import SessionLocal, get_db
from app.ml.forecasting import forecast_daily_demand
from app.models import ConsumptionHistory, Prediction, PredictionJob, User
from app.schemas import (
    ModelComparisonOut,
    PredictionCompareOut,
    PredictionJobOut,
    PredictionOut,
    PredictionRunRequest,
    PredictionStatusOut,
)
from app.services.prediction_worker import prediction_worker
from app.services.predictions_service import run_predictions
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])

logger = logging.getLogger("zeroout.predictions")


def _persist_job_outcome(job_pk: int, status: str, count: int | None, error: str | None) -> None:
    """Persist a worker outcome via the session factory (keeps the legacy name)."""
    persist_job_outcome(SessionLocal, job_pk, status, count, error)


def _reconcile_job(db: Session, row: PredictionJob) -> PredictionJob:
    """Bridge worker-local completion back into the persisted row when the
    execution session and the request session are different databases
    (e.g. dependency-overridden test DBs). In production both are the same
    database and the completion callback has already persisted the outcome."""
    if row.status in ("completed", "failed"):
        return row
    worker_job = prediction_worker.get_job(str(row.id))
    if worker_job is None or worker_job["status"] not in ("completed", "failed"):
        return row
    row.status = worker_job["status"]
    row.predictions_count = worker_job["last_count"]
    row.error_message = worker_job["last_error"]
    row.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return row



@router.post("/run")
@limiter.limit("10/minute")
def trigger_predictions(
    request: Request,
    payload: PredictionRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    """Run demand forecasting and stockout risk evaluation for the authorized scope.

    A DB-persisted prediction job is created first (prediction_jobs), so
    status is consistent across instances/workers. On Vercel the job runs
    inline/synchronously and returns 200 with the completed job; elsewhere
    it is queued to the background worker and returns 202 with the queued
    job. Poll GET /api/predictions/status?job_id=<id> for completion.
    """
    fac_id = resolve_facility_scope(current_user, payload.facility_id)
    user_id = current_user.id
    job = PredictionJob(
        status="queued",
        facility_id=fac_id,
        medicine_id=payload.medicine_id,
        requested_by_user_id=user_id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    job_pk = job.id

    if os.getenv("VERCEL") == "1":
        # Serverless: daemon threads freeze after the invocation returns,
        # so run inline on this request's session and persist the outcome.
        job.status = "running"
        job.started_at = datetime.now(UTC)
        db.commit()
        try:
            preds = run_predictions(db, facility_id=fac_id, medicine_id=payload.medicine_id)
        except Exception:
            logger.exception("Inline prediction job %s failed", job_pk)
            job.status = "failed"
            job.error_message = "Prediction job failed; see server logs"
            job.completed_at = datetime.now(UTC)
            db.commit()
            raise HTTPException(status_code=500, detail="Prediction job failed") from None
        job.status = "completed"
        job.predictions_count = len(preds)
        job.completed_at = datetime.now(UTC)
        log_audit(
            db,
            user_id,
            "PREDICTIONS_RUN",
            "prediction",
            None,
            f"Executed stockout & ML demand forecasting inline (serverless) "
            f"job {job_pk} for {len(preds)} facility-medicine pairs.",
        )
        db.commit()
        db.refresh(job)
        return JSONResponse(status_code=200, content=PredictionJobOut.model_validate(job).model_dump(mode="json"))

    def _runner(session: Session) -> list[Prediction]:
        """Worker runner: mark the persisted job running, then execute run_predictions on the worker session."""
        row = session.get(PredictionJob, job_pk)
        if row is not None:
            row.status = "running"
            row.started_at = datetime.now(UTC)
            session.commit()
        return run_predictions(session, facility_id=fac_id, medicine_id=payload.medicine_id)

    def _on_complete(count: int) -> None:
        """Worker completion callback: persist completed outcome + count for the job."""
        _persist_job_outcome(job_pk, "completed", count, None)

    def _on_failure(error: str) -> None:
        """Worker failure callback: persist failed outcome with the generic error string."""
        _persist_job_outcome(job_pk, "failed", None, error)

    prediction_worker.submit(
        runner=_runner,
        job_id=str(job_pk),
        coalesce=False,
        on_complete=_on_complete,
        on_failure=_on_failure,
        facility_id=fac_id,
        medicine_id=payload.medicine_id,
    )
    log_audit(
        db,
        user_id,
        "PREDICTIONS_REQUESTED",
        "prediction",
        None,
        f"Dispatched asynchronous stockout forecasting job {job_pk}.",
    )
    db.commit()
    db.refresh(job)
    return JSONResponse(status_code=202, content=PredictionJobOut.model_validate(job).model_dump(mode="json"))


@router.get("", response_model=list[PredictionOut])
def list_predictions(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PredictionOut]:
    """List persisted stockout predictions ordered by lowest days of stock."""
    facility_id = resolve_facility_scope(current_user, facility_id)

    # No synchronous ML retraining on GET: predictions are warmed by the
    # background worker at startup and refreshed via POST /run.
    q = db.query(Prediction)
    if facility_id is not None:
        q = q.filter(Prediction.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Prediction.medicine_id == medicine_id)
    if risk_level:
        q = q.filter(Prediction.risk_level == risk_level)

    preds = q.order_by(Prediction.days_of_stock.asc()).offset(offset).limit(limit).all()
    return _serialize_predictions(db, preds)


@router.get("/status", response_model=PredictionStatusOut)
def prediction_warmup_status(
    job_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionStatusOut:
    """Return the persisted prediction job status (prediction_jobs) and the
    persisted prediction count for the caller's scope. Without job_id the
    latest job in scope is reported (idle when none exists yet)."""
    facility_id = resolve_facility_scope(current_user, None)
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
        row = _reconcile_job(db, row)
    else:
        latest_q = db.query(PredictionJob)
        if facility_id is not None:
            latest_q = latest_q.filter(PredictionJob.facility_id == facility_id)
        latest = latest_q.order_by(PredictionJob.id.desc()).first()
        if latest is not None:
            row = _reconcile_job(db, latest)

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


@router.get("/{prediction_id}", response_model=PredictionOut)
def get_prediction(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionOut:
    """GET /api/predictions/{id}: one persisted prediction, facility-checked (403 out of scope)."""
    p = db.query(Prediction).filter(Prediction.id == prediction_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    verify_facility_access(current_user, p.facility_id)
    return _serialize_prediction(db, p)


@router.get("/{prediction_id}/compare", response_model=PredictionCompareOut)
def compare_prediction_models(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionCompareOut:
    """GET /api/predictions/{id}/compare: fresh MA/RF/GB comparison for the pair's full history."""
    p = db.query(Prediction).filter(Prediction.id == prediction_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    verify_facility_access(current_user, p.facility_id)
    rows = (
        db.query(
            ConsumptionHistory.quantity_consumed,
            ConsumptionHistory.consumption_date,
            ConsumptionHistory.stockout_censored,
        )
        .filter(
            ConsumptionHistory.facility_id == p.facility_id,
            ConsumptionHistory.medicine_id == p.medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.asc())
        .all()
    )
    forecast = forecast_daily_demand(
        [r[0] for r in rows],
        medicine_id=p.medicine_id,
        facility_id=p.facility_id,
        end_date=rows[-1][1] if rows else None,
        censored=[bool(r[2]) for r in rows],
    )
    return PredictionCompareOut(
        prediction_id=p.id,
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
