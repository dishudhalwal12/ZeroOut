import json
import logging
import os
from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user, verify_facility_access
from app.core.security import limiter
from app.database.session import SessionLocal, get_db
from app.ml.forecasting import forecast_daily_demand
from app.models import ConsumptionHistory, Inventory, Prediction, PredictionJob, User
from app.schemas import (
    ModelComparisonOut,
    PredictionCompareOut,
    PredictionJobOut,
    PredictionOut,
    PredictionRunRequest,
    PredictionStatusOut,
)
from app.services._common import get_usable_stock_map
from app.services.prediction_worker import prediction_worker
from app.services.predictions_service import run_predictions
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps, resolve_facility_scope

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])

logger = logging.getLogger("zeroout.predictions")


def _persist_job_outcome(job_pk: int, status: str, count: int | None, error: str | None) -> None:
    """Record a worker job's terminal outcome in prediction_jobs (own session)."""
    db = SessionLocal()
    try:
        row = db.get(PredictionJob, job_pk)
        if row is None:
            return
        row.status = status
        if count is not None:
            row.predictions_count = count
        row.error_message = error
        row.completed_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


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
    row.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def _parse_feature_importances(raw: str | None) -> dict[str, float]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    result: dict[str, float] = {}
    for key, value in parsed.items():
        if isinstance(value, (int, float)):
            result[str(key)] = float(value)
    return result


def _serialize_predictions(db: Session, preds: List[Prediction]) -> List[PredictionOut]:
    if not preds:
        return []
    fac_map, med_map = get_facility_and_medicine_maps(db)
    fac_ids = list({p.facility_id for p in preds})
    med_ids = list({p.medicine_id for p in preds})
    invs = (
        db.query(Inventory)
        .filter(Inventory.facility_id.in_(fac_ids), Inventory.medicine_id.in_(med_ids))
        .all()
    )
    inv_map = {(inv.facility_id, inv.medicine_id): inv for inv in invs}
    usable_map = get_usable_stock_map(db, invs, date.today())

    out: List[PredictionOut] = []
    for p in preds:
        fac = fac_map.get(p.facility_id)
        med = med_map.get(p.medicine_id)
        inv = inv_map.get((p.facility_id, p.medicine_id))
        usable = usable_map.get(inv.id, 0) if inv else 0
        out.append(
            PredictionOut(
                id=p.id,
                facility_id=p.facility_id,
                facility_name=fac.facility_name if fac else "Unknown",
                medicine_id=p.medicine_id,
                medicine_name=med.medicine_name if med else "Unknown",
                medicine_code=med.medicine_code if med else "",
                available_stock=usable,
                safety_stock=med.minimum_safety_stock if med else 0,
                predicted_daily_demand=p.predicted_daily_demand,
                demand_low=p.demand_low,
                demand_high=p.demand_high,
                days_of_stock=p.days_of_stock,
                dos_low=p.dos_low,
                dos_high=p.dos_high,
                predicted_stockout_date=p.predicted_stockout_date,
                stockout_date_earliest=p.stockout_date_earliest,
                stockout_date_latest=p.stockout_date_latest,
                risk_level=p.risk_level,
                model_name=p.model_name,
                mae=p.mae,
                rmse=p.rmse,
                reorder_point=p.reorder_point,
                confidence_note=p.confidence_note,
                contributing_factors=p.contributing_factors,
                model_feature_importances=_parse_feature_importances(p.model_feature_importances),
                generated_at=p.generated_at,
            )
        )
    return out


def _serialize_prediction(db: Session, p: Prediction) -> PredictionOut:
    """Serialize a single prediction through the shared bulk serializer."""
    return _serialize_predictions(db, [p])[0]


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
        job.started_at = datetime.now(timezone.utc)
        db.commit()
        try:
            preds = run_predictions(db, facility_id=fac_id, medicine_id=payload.medicine_id)
        except Exception:
            logger.exception("Inline prediction job %s failed", job_pk)
            job.status = "failed"
            job.error_message = "Prediction job failed; see server logs"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            raise HTTPException(status_code=500, detail="Prediction job failed") from None
        job.status = "completed"
        job.predictions_count = len(preds)
        job.completed_at = datetime.now(timezone.utc)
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

    def _runner(session: Session) -> List[Prediction]:
        row = session.get(PredictionJob, job_pk)
        if row is not None:
            row.status = "running"
            row.started_at = datetime.now(timezone.utc)
            session.commit()
        return run_predictions(session, facility_id=fac_id, medicine_id=payload.medicine_id)

    def _on_complete(count: int) -> None:
        _persist_job_outcome(job_pk, "completed", count, None)

    def _on_failure(error: str) -> None:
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


@router.get("", response_model=List[PredictionOut])
def list_predictions(
    facility_id: Optional[int] = Query(default=None),
    medicine_id: Optional[int] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[PredictionOut]:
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
    job_id: Optional[str] = Query(default=None),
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

    row: Optional[PredictionJob] = None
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
