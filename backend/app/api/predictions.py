"""
Stockout prediction endpoints (prefix /api/predictions).

Thin HTTP layer: job dispatch orchestration only (inline on Vercel,
queued locally). Queries and status logic live in predictions_service;
job persistence lives in prediction_jobs_service; serialization in
serializers.
"""

import logging
import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import Limit500, Offset
from app.core.permissions import get_current_user, verify_facility_access
from app.core.security import limiter
from app.database.session import SessionLocal, get_db
from app.models import Prediction, PredictionJob, User
from app.schemas import (
    PredictionCompareOut,
    PredictionJobOut,
    PredictionOut,
    PredictionRunRequest,
    PredictionStatusOut,
)
from app.services import prediction_jobs_service
from app.services.prediction_worker import prediction_worker
from app.services.predictions_queries import (
    compare_prediction_models,
    get_prediction,
    get_prediction_status,
)
from app.services.predictions_queries import (
    list_predictions as list_prediction_rows,
)
from app.services.predictions_service import run_predictions
from app.services.serializers import (
    parse_feature_importances as _parse_feature_importances,
)
from app.services.serializers import (
    serialize_prediction,
    serialize_predictions,
)
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])

logger = logging.getLogger("zeroout.predictions")

__all__ = ["_parse_feature_importances", "router"]


def _persist_job_outcome(job_pk: int, status: str, count: int | None, error: str | None) -> None:
    """Persist a worker outcome via the session factory (keeps the legacy name)."""
    prediction_jobs_service.persist_job_outcome(SessionLocal, job_pk, status, count, error)


def _run_inline_job(
    db: Session, job: PredictionJob, job_pk: int, fac_id: int | None, medicine_id: int | None, user_id: int
) -> JSONResponse:
    """Serverless path: run inline on this session (daemon threads freeze after invocation)."""
    job.status = "running"
    job.started_at = datetime.now(UTC)
    db.commit()
    try:
        preds = run_predictions(db, facility_id=fac_id, medicine_id=medicine_id)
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


def _queue_background_job(
    db: Session, job: PredictionJob, job_pk: int, fac_id: int | None, medicine_id: int | None, user_id: int
) -> JSONResponse:
    """Persistent-runtime path: dispatch to the worker, poll via /status."""

    def _runner(session: Session) -> list[Prediction]:
        """Worker runner: mark the persisted job running, then execute run_predictions on the worker session."""
        row = session.get(PredictionJob, job_pk)
        if row is not None:
            row.status = "running"
            row.started_at = datetime.now(UTC)
            session.commit()
        return run_predictions(session, facility_id=fac_id, medicine_id=medicine_id)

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
        medicine_id=medicine_id,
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
    job = prediction_jobs_service.create_prediction_job(db, fac_id, payload.medicine_id, user_id)
    job_pk = job.id
    if os.getenv("VERCEL") == "1":
        return _run_inline_job(db, job, job_pk, fac_id, payload.medicine_id, user_id)
    return _queue_background_job(db, job, job_pk, fac_id, payload.medicine_id, user_id)


@router.get("", response_model=list[PredictionOut])
def list_predictions(
    facility_id: int | None = None,
    medicine_id: int | None = None,
    risk_level: str | None = None,
    limit: Limit500 = 500,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PredictionOut]:
    """List persisted stockout predictions ordered by lowest days of stock."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    # No synchronous ML retraining on GET: predictions are warmed by the
    # background worker at startup and refreshed via POST /run.
    preds = list_prediction_rows(db, facility_id, medicine_id, risk_level, limit, offset)
    return serialize_predictions(db, preds)


@router.get("/status", response_model=PredictionStatusOut)
def prediction_warmup_status(
    job_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionStatusOut:
    """Return the persisted prediction job status (prediction_jobs) and the
    persisted prediction count for the caller's scope. Without job_id the
    latest job in scope is reported (idle when none exists yet)."""
    facility_id = resolve_facility_scope(current_user, None)
    return get_prediction_status(db, facility_id, job_id)


@router.get("/{prediction_id}", response_model=PredictionOut)
def get_prediction_endpoint(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionOut:
    """GET /api/predictions/{id}: one persisted prediction, facility-checked."""
    p = get_prediction(db, prediction_id)
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    verify_facility_access(current_user, p.facility_id)
    return serialize_prediction(db, p)


@router.get("/{prediction_id}/compare", response_model=PredictionCompareOut)
def compare_prediction_models_endpoint(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PredictionCompareOut:
    """GET /api/predictions/{id}/compare: fresh MA/RF/GB comparison for the pair's history."""
    p = get_prediction(db, prediction_id)
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    verify_facility_access(current_user, p.facility_id)
    return compare_prediction_models(db, p)
