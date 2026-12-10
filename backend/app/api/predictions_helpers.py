"""Prediction serialization and job-outcome persistence helpers.

Split from ``app.api.predictions`` (which keeps routing, RBAC, and job
dispatch) so the router stays under the 380-line budget. Serializers
batch-load facility/medicine/inventory maps once for the whole page
(no N+1), and ``persist_job_outcome`` records a worker outcome in its
own session via an injectable session factory.
"""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.models import Inventory, Prediction, PredictionJob
from app.schemas import PredictionOut
from app.services._common import get_usable_stock_map
from app.utils.queries import get_facility_and_medicine_maps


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


def _parse_feature_importances(raw: str | None) -> dict[str, float]:
    """Parse stored feature-importance JSON into float values only ({} for missing/invalid/non-object)."""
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


def _serialize_predictions(db: Session, preds: list[Prediction]) -> list[PredictionOut]:
    """Bulk-serialize predictions with one facility map, one medicine map, and one usable-stock map (no N+1)."""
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

    out: list[PredictionOut] = []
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
