"""Prediction runs: ML demand forecasts + stockout evaluation + persistence."""

import json
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session, joinedload

from app.algorithms.stockout import IncomingStock, evaluate_stockout
from app.ml.forecasting import forecast_daily_demand
from app.models import (
    Alert,
    ConsumptionHistory,
    Facility,
    Inventory,
    Medicine,
    Prediction,
    PurchaseOrder,
)
from app.services._common import get_average_lead_time, get_usable_stock_map
from app.services.expiry_service import invalidate_expiry_cache

# Explicit documented loading bounds for a prediction run: the seeded
# network has 356 inventory pairs / 24,120 consumption rows, so these caps
# are far above single-network scale while keeping every query finite.
MAX_PREDICTION_INVENTORIES = 10_000
MAX_CONSUMPTION_ROWS = 200_000
MAX_PREDICTION_ROWS = 10_000
MAX_INCOMING_PO_ROWS = 10_000


def run_predictions(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
) -> list[Prediction]:
    """
    Forecast + evaluate + persist predictions for the requested scope.

    Bulk-loads inventories (eager facility/medicine), consumption history,
    incoming POs, existing predictions, and unresolved alerts with explicit
    caps; upserts one Prediction per pair, raises Critical/High alerts
    once, commits atomically, and invalidates the expiry cache. Returns
    the persisted Prediction rows (fresh query when ids exist).
    """
    ref_date = date.today()
    lead_time = get_average_lead_time(db)

    query = (
        db.query(Inventory)
        .join(Facility)
        .join(Medicine)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
        .filter(
            Facility.is_active.is_(True),
            Medicine.is_active.is_(True),
        )
    )
    if facility_id is not None:
        query = query.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        query = query.filter(Inventory.medicine_id == medicine_id)

    inventories = query.limit(MAX_PREDICTION_INVENTORIES).all()
    if not inventories:
        return []

    usable_map = get_usable_stock_map(db, inventories, ref_date)

    # Bulk-load consumption history (quantities + dates + censoring flags so
    # calendar features anchor on real dates and censored targets are
    # excluded from ML training rows)
    cons_q = db.query(
        ConsumptionHistory.facility_id,
        ConsumptionHistory.medicine_id,
        ConsumptionHistory.quantity_consumed,
        ConsumptionHistory.consumption_date,
        ConsumptionHistory.stockout_censored,
    )
    if facility_id is not None:
        cons_q = cons_q.filter(ConsumptionHistory.facility_id == facility_id)
    if medicine_id is not None:
        cons_q = cons_q.filter(ConsumptionHistory.medicine_id == medicine_id)
    cons_rows = cons_q.order_by(ConsumptionHistory.consumption_date.asc()).limit(MAX_CONSUMPTION_ROWS).all()
    series_map: dict[tuple[int, int], list[int]] = {}
    dates_map: dict[tuple[int, int], list[date]] = {}
    censored_map: dict[tuple[int, int], list[bool]] = {}
    for fid, mid, qty, cdate, censored_flag in cons_rows:
        series_map.setdefault((fid, mid), []).append(qty)
        dates_map.setdefault((fid, mid), []).append(cdate)
        censored_map.setdefault((fid, mid), []).append(bool(censored_flag))

    # Bulk-load incoming confirmed/approved POs
    po_q = db.query(PurchaseOrder).filter(
        PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
        PurchaseOrder.expected_delivery_date >= ref_date,
    )
    if facility_id is not None:
        po_q = po_q.filter(PurchaseOrder.facility_id == facility_id)
    if medicine_id is not None:
        po_q = po_q.filter(PurchaseOrder.medicine_id == medicine_id)
    incoming_map: dict[tuple[int, int], list[IncomingStock]] = {}
    for po in po_q.limit(MAX_INCOMING_PO_ROWS).all():
        incoming_map.setdefault((po.facility_id, po.medicine_id), []).append(
            IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity)
        )

    # Bulk-load existing predictions & unresolved stockout alerts
    pred_q = db.query(Prediction)
    alert_q = db.query(Alert.facility_id, Alert.medicine_id).filter(
        Alert.alert_type == "stockout_risk",
        Alert.is_resolved.is_(False),
    )
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
        alert_q = alert_q.filter(Alert.facility_id == facility_id)
    if medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == medicine_id)
        alert_q = alert_q.filter(Alert.medicine_id == medicine_id)

    pred_map: dict[tuple[int, int], Prediction] = {
        (p.facility_id, p.medicine_id): p for p in pred_q.limit(MAX_PREDICTION_ROWS).all()
    }
    unresolved_alerts = {(fid, mid) for fid, mid in alert_q.limit(MAX_PREDICTION_ROWS).all()}

    generated: list[Prediction] = []
    now = datetime.now(UTC)

    for inv in inventories:
        key = (inv.facility_id, inv.medicine_id)
        series = series_map.get(key, [])
        pair_dates = dates_map.get(key, [])
        forecast = forecast_daily_demand(
            series,
            medicine_id=inv.medicine_id,
            facility_id=inv.facility_id,
            end_date=pair_dates[-1] if pair_dates else None,
            censored=censored_map.get(key),
        )
        usable = usable_map.get(inv.id, 0)
        incoming = incoming_map.get(key, [])

        stockout = evaluate_stockout(
            usable_stock=usable,
            average_daily_demand=forecast.predicted_daily_demand,
            lead_time_days=lead_time,
            safety_stock=inv.medicine.minimum_safety_stock,
            ref_date=ref_date,
            criticality=inv.medicine.criticality,
            incoming_orders=incoming,
            demand_low=forecast.demand_low,
            demand_high=forecast.demand_high,
        )

        # Upsert latest prediction per (facility_id, medicine_id)
        pred = pred_map.get(key)
        if pred is None:
            pred = Prediction(facility_id=inv.facility_id, medicine_id=inv.medicine_id)
            db.add(pred)
            pred_map[key] = pred

        pred.predicted_daily_demand = stockout.average_daily_demand
        pred.days_of_stock = stockout.days_of_stock
        pred.predicted_stockout_date = stockout.predicted_stockout_date
        pred.risk_level = stockout.risk_level
        pred.model_name = forecast.model_name
        pred.mae = forecast.mae
        pred.rmse = forecast.rmse
        pred.reorder_point = stockout.reorder_point
        pred.confidence_note = forecast.confidence_note
        pred.contributing_factors = stockout.contributing_factors
        pred.demand_low = stockout.demand_low
        pred.demand_high = stockout.demand_high
        pred.dos_low = stockout.dos_low
        pred.dos_high = stockout.dos_high
        pred.stockout_date_earliest = stockout.stockout_date_earliest
        pred.stockout_date_latest = stockout.stockout_date_latest
        pred.model_feature_importances = json.dumps(forecast.model_feature_importances)
        pred.generated_at = now
        generated.append(pred)

        if stockout.risk_level in ("Critical", "High") and key not in unresolved_alerts:
            unresolved_alerts.add(key)
            db.add(
                Alert(
                    facility_id=inv.facility_id,
                    medicine_id=inv.medicine_id,
                    alert_type="stockout_risk",
                    severity=stockout.risk_level.lower(),
                    title=f"{stockout.risk_level} Stockout Risk: {inv.medicine.medicine_name} at {inv.facility.facility_code}",
                    message=(
                        f"Usable stock: {usable} {inv.medicine.unit} | "
                        f"Demand: {stockout.average_daily_demand}/day | DOS: {stockout.days_of_stock} days."
                    ),
                    is_resolved=False,
                )
            )

    db.commit()
    # Predictions feed the expiry projection's demand map; drop cached payloads
    # so expiry views never serve projections computed from stale demand.
    invalidate_expiry_cache()
    pred_ids = [p.id for p in generated if p.id is not None]
    if pred_ids:
        return db.query(Prediction).filter(Prediction.id.in_(pred_ids)).all()
    return generated
