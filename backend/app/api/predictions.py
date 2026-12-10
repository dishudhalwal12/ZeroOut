import json
import os
from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user, verify_facility_access
from app.core.security import limiter
from app.database.session import get_db
from app.ml.forecasting import forecast_daily_demand
from app.models import ConsumptionHistory, Inventory, Prediction, User
from app.schemas import PredictionOut, PredictionRunAccepted, PredictionRunRequest
from app.services._common import get_usable_stock_map
from app.services.prediction_worker import prediction_worker
from app.services.predictions_service import run_predictions
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps, resolve_facility_scope

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])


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


@router.post("/run", response_model=List[PredictionOut])
@limiter.limit("10/minute")
def trigger_predictions(
    request: Request,
    payload: PredictionRunRequest,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response | List[PredictionOut]:
    """Run demand forecasting and stockout risk evaluation for the authorized scope.

    By default this dispatches asynchronously (202 Accepted with a job_id;
    poll GET /api/predictions/status). ``?sync=true`` keeps the legacy
    synchronous behaviour for CLI/tests that need the rows immediately.
    """
    fac_id = resolve_facility_scope(current_user, payload.facility_id)
    if sync:
        preds = run_predictions(db, facility_id=fac_id, medicine_id=payload.medicine_id)
        log_audit(
            db,
            current_user.id,
            "PREDICTIONS_RUN",
            "prediction",
            None,
            f"Executed stockout & ML demand forecasting for {len(preds)} facility-medicine pairs.",
        )
        db.commit()
        return _serialize_predictions(db, preds)

    if os.getenv("VERCEL") == "1":
        # Serverless: daemon threads freeze after the invocation returns,
        # so run the scoped job inline on this request's session. The job
        # is already completed when the 202 is returned, and stays
        # tracked in the worker registry for the first /status poll.
        def _inline_runner(session: Session) -> List[Prediction]:
            return run_predictions(session, facility_id=fac_id, medicine_id=payload.medicine_id)

        # Capture before the run: the worker closes its session on
        # completion, which would detach current_user afterwards.
        user_id = current_user.id
        job = prediction_worker.run_inline(
            runner=_inline_runner,
            session_factory=lambda: db,
            facility_id=fac_id,
            medicine_id=payload.medicine_id,
        )
        log_audit(
            db,
            user_id,
            "PREDICTIONS_RUN",
            "prediction",
            None,
            f"Executed stockout & ML demand forecasting inline (serverless) "
            f"job {job['job_id']} for {job['last_count']} facility-medicine pairs.",
        )
        db.commit()
        accepted = PredictionRunAccepted(job_id=job["job_id"], status=job["status"], sync=False)
        return JSONResponse(status_code=202, content=accepted.model_dump(mode="json"))

    def _runner(session: Session) -> List[Prediction]:
        return run_predictions(session, facility_id=fac_id, medicine_id=payload.medicine_id)

    job_id = prediction_worker.submit(runner=_runner, facility_id=fac_id, medicine_id=payload.medicine_id)
    log_audit(
        db,
        current_user.id,
        "PREDICTIONS_REQUESTED",
        "prediction",
        None,
        f"Dispatched asynchronous stockout forecasting job {job_id}.",
    )
    db.commit()
    accepted = PredictionRunAccepted(job_id=job_id or "", status="running", sync=False)
    return JSONResponse(status_code=202, content=accepted.model_dump(mode="json"))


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


@router.get("/status")
def prediction_warmup_status(
    job_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return background prediction job status and persisted prediction count for the caller's scope."""
    facility_id = resolve_facility_scope(current_user, None)
    status_info: dict[str, object] = dict(prediction_worker.get_status())
    if job_id:
        job = prediction_worker.get_job(job_id)
        if job is not None and facility_id is not None and job["facility_id"] != facility_id:
            # A facility-scoped caller may not inspect another facility's
            # (or a network-wide) job.
            raise HTTPException(status_code=403, detail="Access denied for the requested job")
        status_info["job"] = job
        if job is not None:
            status_info["job_id"] = job["job_id"]
            status_info["status"] = job["status"]
    pred_q = db.query(Prediction)
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
    persisted = pred_q.count()
    status_info["persisted_predictions"] = persisted
    if facility_id is not None:
        # Scoped callers must not see the network-wide worker count.
        status_info["last_count"] = persisted
    return status_info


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


@router.get("/{prediction_id}/compare")
def compare_prediction_models(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    p = db.query(Prediction).filter(Prediction.id == prediction_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    verify_facility_access(current_user, p.facility_id)
    rows = (
        db.query(ConsumptionHistory.quantity_consumed)
        .filter(
            ConsumptionHistory.facility_id == p.facility_id,
            ConsumptionHistory.medicine_id == p.medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.asc())
        .all()
    )
    forecast = forecast_daily_demand(
        [r[0] for r in rows], medicine_id=p.medicine_id, facility_id=p.facility_id
    )
    return {
        "prediction_id": p.id,
        "selected_model": forecast.model_name,
        "history_days": len(rows),
        "confidence_note": forecast.confidence_note,
        "models": forecast.model_comparison,
        "demand_low": forecast.demand_low,
        "demand_high": forecast.demand_high,
        "model_feature_importances": forecast.model_feature_importances,
    }
