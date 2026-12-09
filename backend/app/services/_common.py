"""Shared stock helpers used by the domain intelligence services."""

from datetime import date
from typing import Dict, List

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.algorithms.stockout import IncomingStock
from app.models import Inventory, MedicineBatch, PurchaseOrder, Supplier


def get_usable_stock(db: Session, inv: Inventory, ref_date: date) -> int:
    batches = db.query(MedicineBatch).filter(MedicineBatch.inventory_id == inv.id).all()
    if batches:
        non_expired_qty = sum(b.quantity for b in batches if b.expiry_date > ref_date)
        return max(0, non_expired_qty - inv.reserved_quantity)
    return max(0, inv.total_quantity - inv.reserved_quantity)


def get_usable_stock_map(db: Session, inventories: List[Inventory], ref_date: date) -> Dict[int, int]:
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
    result: Dict[int, int] = {}
    for inv in inventories:
        stats = batch_stats.get(inv.id)
        if stats and stats[0] > 0:
            result[inv.id] = max(0, stats[1] - inv.reserved_quantity)
        else:
            result[inv.id] = max(0, inv.total_quantity - inv.reserved_quantity)
    return result


def get_average_lead_time(db: Session) -> int:
    avg_lt = db.query(func.avg(Supplier.average_lead_time_days)).filter(Supplier.is_active.is_(True)).scalar()
    return max(3, int(round(avg_lt))) if avg_lt else 7


def _get_incoming_orders(db: Session, facility_id: int, medicine_id: int, ref_date: date) -> List[IncomingStock]:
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


# Public alias (the leading-underscore original is kept for compatibility).
get_incoming_orders = _get_incoming_orders
