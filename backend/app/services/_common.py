"""Shared stock helpers used by the domain intelligence services."""

from datetime import UTC, date, datetime

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.algorithms.stockout import IncomingStock
from app.models import ConsumptionHistory, Inventory, MedicineBatch, Prediction, PurchaseOrder, Supplier


def get_usable_stock(db: Session, inv: Inventory, ref_date: date) -> int:
    """Usable stock for one inventory: non-expired batch units minus reserved (aggregate fallback)."""
    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    if batches:
        non_expired_qty = sum(b.quantity for b in batches if b.expiry_date > ref_date)
        return max(0, non_expired_qty - inv.reserved_quantity)
    return max(0, inv.total_quantity - inv.reserved_quantity)


def get_usable_stock_map(db: Session, inventories: list[Inventory], ref_date: date) -> dict[int, int]:
    """Compute usable stock for a list of Inventory rows in a single aggregate query."""
    if not inventories:
        return {}
    inv_ids = [inv.id for inv in inventories]
    rows = (
        db.query(
            MedicineBatch.inventory_id,
            func.count(MedicineBatch.id),
            func.coalesce(
                func.sum(case((MedicineBatch.expiry_date > ref_date, MedicineBatch.quantity), else_=0)),
                0,
            ),
        )
        .filter(MedicineBatch.inventory_id.in_(inv_ids))
        .group_by(MedicineBatch.inventory_id)
        .all()
    )
    batch_stats = {inv_id: (cnt, int(non_exp or 0)) for inv_id, cnt, non_exp in rows}
    result: dict[int, int] = {}
    for inv in inventories:
        stats = batch_stats.get(inv.id)
        if stats and stats[0] > 0:
            result[inv.id] = max(0, stats[1] - inv.reserved_quantity)
        else:
            result[inv.id] = max(0, inv.total_quantity - inv.reserved_quantity)
    return result


def get_average_lead_time(db: Session) -> int:
    """Mean lead time over active suppliers, rounded, floored at 3 days (default 7 when none)."""
    avg_lt = db.query(func.avg(Supplier.average_lead_time_days)).filter(Supplier.is_active.is_(True)).scalar()
    return max(3, int(round(avg_lt))) if avg_lt else 7


def get_incoming_orders(db: Session, facility_id: int, medicine_id: int, ref_date: date) -> list[IncomingStock]:
    """Confirmed/in-transit POs due on/after ref_date for one pair, as IncomingStock rows."""
    pos = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.facility_id == facility_id,
            PurchaseOrder.medicine_id == medicine_id,
            PurchaseOrder.status.in_(["confirmed", "approved", "ordered", "in_transit"]),
            PurchaseOrder.expected_delivery_date >= ref_date,
        )
        .all()
    )
    return [IncomingStock(delivery_date=po.expected_delivery_date, quantity=po.quantity) for po in pos]


def _as_aware(value: datetime | None) -> datetime | None:
    """Coerce a possibly-naive datetime to timezone-aware UTC (SQLite returns naive values)."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def predictions_are_stale(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
) -> bool:
    """True when predictions are missing or predate the latest stock mutation.

    Compares the newest ``Prediction.generated_at`` against the newest
    ``Inventory.updated_at`` and ``ConsumptionHistory.consumption_date``
    in the requested scope, so analyze endpoints refresh forecasts
    whenever underlying inventory/consumption data changed afterwards.
    """
    pred_q = db.query(func.max(Prediction.generated_at))
    inv_q = db.query(func.max(Inventory.updated_at))
    cons_q = db.query(func.max(ConsumptionHistory.consumption_date))
    if facility_id is not None:
        pred_q = pred_q.filter(Prediction.facility_id == facility_id)
        inv_q = inv_q.filter(Inventory.facility_id == facility_id)
        cons_q = cons_q.filter(ConsumptionHistory.facility_id == facility_id)
    if medicine_id is not None:
        pred_q = pred_q.filter(Prediction.medicine_id == medicine_id)
        inv_q = inv_q.filter(Inventory.medicine_id == medicine_id)
        cons_q = cons_q.filter(ConsumptionHistory.medicine_id == medicine_id)
    latest_pred = _as_aware(pred_q.scalar())
    if latest_pred is None:
        return True
    latest_inv = _as_aware(inv_q.scalar())
    if latest_inv is not None and latest_inv > latest_pred:
        return True
    latest_cons = cons_q.scalar()
    if latest_cons is not None and latest_cons > latest_pred.date():
        return True
    return False


def history_demand_map(
    db: Session, ref_date: date, window_days: int = 30
) -> dict[tuple[int, int], float]:
    """Mean daily consumption over the trailing window, per (facility, medicine)."""
    from datetime import timedelta

    since = ref_date - timedelta(days=window_days)
    rows = (
        db.query(
            ConsumptionHistory.facility_id,
            ConsumptionHistory.medicine_id,
            func.avg(ConsumptionHistory.quantity_consumed),
        )
        .filter(ConsumptionHistory.consumption_date >= since)
        .group_by(ConsumptionHistory.facility_id, ConsumptionHistory.medicine_id)
        .all()
    )
    return {(fid, mid): float(avg or 0.0) for fid, mid, avg in rows}
