"""Persisted prediction-job lifecycle (extracted from the predictions router)."""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import PredictionJob


def create_prediction_job(
    db: Session, facility_id: int | None, medicine_id: int | None, requested_by_user_id: int
) -> PredictionJob:
    """Insert the queued prediction_jobs row and return it (committed + refreshed)."""
    job = PredictionJob(
        status="queued",
        facility_id=facility_id,
        medicine_id=medicine_id,
        requested_by_user_id=requested_by_user_id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def persist_job_outcome(
    session_factory: Callable[[], Session], job_pk: int, status: str, count: int | None, error: str | None
) -> None:
    """Record a worker job's terminal outcome in prediction_jobs (own session)."""
    db = session_factory()
    try:
        row = db.get(PredictionJob, job_pk)
        if row is None:
            return
        row.status = status
        if count is not None:
            row.predictions_count = count
        row.error_message = error
        row.completed_at = datetime.now(UTC)
        db.commit()
    finally:
        db.close()


def reconcile_job(db: Session, row: PredictionJob) -> PredictionJob:
    """Bridge worker-local completion back into the persisted row when the
    execution session and the request session are different databases
    (e.g. dependency-overridden test DBs). In production both are the same
    database and the completion callback has already persisted the outcome."""
    # Imported lazily: prediction_worker imports predictions_service, which
    # imports this module for reconcile_job (cycle).
    from app.services.prediction_worker import prediction_worker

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
