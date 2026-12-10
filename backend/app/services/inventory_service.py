"""Inventory and consumption operations (extracted from the inventory router)."""

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import verify_facility_access
from app.models import ConsumptionHistory, Inventory, MedicineBatch, User
from app.schemas import ConsumptionCreate, InventoryCreate, InventoryUpdate
from app.services.expiry_service import invalidate_expiry_cache
from app.utils.audit import log_audit

# Consumption-history length returned per inventory pair.
HISTORY_LIMIT = 90
# Shelf life (days) for adjustment batches created by a stock increase.
ADJUSTMENT_BATCH_SHELF_LIFE_DAYS = 180


def get_inventory(db: Session, inventory_id: int) -> Inventory:
    """Fetch one inventory row or raise 404."""
    inv = db.query(Inventory).filter(Inventory.id == inventory_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found")
    return inv


def list_inventory_rows(
    db: Session, facility_id: int | None, medicine_id: int | None, limit: int, offset: int
) -> list[Inventory]:
    """Facility-scoped bounded inventory list with eager-loaded relations."""
    q = db.query(Inventory).options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
    if facility_id is not None:
        q = q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Inventory.medicine_id == medicine_id)
    return q.order_by(Inventory.id.asc()).offset(offset).limit(limit).all()


def create_inventory(db: Session, payload: InventoryCreate, current_user: User) -> Inventory:
    """Create a facility-medicine inventory row (unique pair); audited, expiry cache invalidated."""
    verify_facility_access(current_user, payload.facility_id)
    if payload.reserved_quantity > payload.total_quantity:
        raise HTTPException(status_code=400, detail="Reserved quantity cannot exceed total quantity")
    existing = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == payload.facility_id,
            Inventory.medicine_id == payload.medicine_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Inventory record already exists for this facility and medicine")
    inv = Inventory(**payload.model_dump())
    db.add(inv)
    db.flush()
    log_audit(
        db,
        current_user.id,
        "INVENTORY_CREATED",
        "inventory",
        inv.id,
        f"Created inventory for facility {inv.facility_id}, medicine {inv.medicine_id} (qty={inv.total_quantity}).",
    )
    db.commit()
    db.refresh(inv)
    invalidate_expiry_cache()
    return inv


def _adjust_batches_for_increase(db: Session, inv: Inventory, delta: int) -> None:
    """Credit a stock increase to the latest non-expired batch, or a new adjustment batch."""
    latest_batch = (
        db.query(MedicineBatch)
        .filter(MedicineBatch.inventory_id == inv.id, MedicineBatch.expiry_date > date.today())
        .order_by(MedicineBatch.expiry_date.desc())
        .first()
    )
    if latest_batch:
        latest_batch.quantity += delta
    else:
        db.add(
            MedicineBatch(
                inventory_id=inv.id,
                batch_number=f"ADJ-{inv.id}-{date.today().strftime('%Y%m%d')}",
                quantity=delta,
                manufacturing_date=date.today(),
                expiry_date=date.today() + timedelta(days=ADJUSTMENT_BATCH_SHELF_LIFE_DAYS),
                storage_requirements=inv.medicine.storage_requirements,
            )
        )


def _adjust_batches_for_decrease(db: Session, inv: Inventory, delta: int) -> None:
    """Deduct a stock decrease from batches in FEFO (earliest-expiry) order."""
    to_deduct = abs(delta)
    batches = (
        db.query(MedicineBatch)
        .filter(MedicineBatch.inventory_id == inv.id, MedicineBatch.quantity > 0)
        .order_by(MedicineBatch.expiry_date.asc())
        .all()
    )
    for b in batches:
        if to_deduct <= 0:
            break
        take = min(b.quantity, to_deduct)
        b.quantity -= take
        to_deduct -= take


def update_inventory(
    db: Session, inventory_id: int, payload: InventoryUpdate, current_user: User
) -> Inventory:
    """Update quantities in an accessible facility (batch-reconciled); audited."""
    inv = get_inventory(db, inventory_id)
    verify_facility_access(current_user, inv.facility_id)
    new_total = payload.total_quantity if payload.total_quantity is not None else inv.total_quantity
    new_reserved = payload.reserved_quantity if payload.reserved_quantity is not None else inv.reserved_quantity
    if new_total < 0 or new_reserved < 0:
        raise HTTPException(status_code=400, detail="Quantities cannot be negative")
    if new_reserved > new_total:
        raise HTTPException(status_code=400, detail="Reserved quantity cannot exceed total quantity")
    delta = new_total - inv.total_quantity
    if delta > 0:
        _adjust_batches_for_increase(db, inv, delta)
    elif delta < 0:
        _adjust_batches_for_decrease(db, inv, delta)
    inv.total_quantity = new_total
    inv.reserved_quantity = new_reserved
    log_audit(
        db,
        current_user.id,
        "INVENTORY_UPDATED",
        "inventory",
        inv.id,
        f"Updated inventory #{inv.id}: total={new_total}, reserved={new_reserved}.",
    )
    db.commit()
    db.refresh(inv)
    invalidate_expiry_cache()
    return inv


def get_inventory_history(
    db: Session, inventory_id: int, current_user: User
) -> list[ConsumptionHistory]:
    """Consumption history for one pair (facility-checked), newest first."""
    inv = get_inventory(db, inventory_id)
    verify_facility_access(current_user, inv.facility_id)
    return (
        db.query(ConsumptionHistory)
        .filter(
            ConsumptionHistory.facility_id == inv.facility_id,
            ConsumptionHistory.medicine_id == inv.medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.desc())
        .limit(HISTORY_LIMIT)
        .all()
    )


def record_consumption(db: Session, payload: ConsumptionCreate, current_user: User) -> ConsumptionHistory:
    """Append a consumption record, deduct stock FEFO-first; audited, cache invalidated."""
    verify_facility_access(current_user, payload.facility_id)
    inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == payload.facility_id,
            Inventory.medicine_id == payload.medicine_id,
        )
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found for the selected facility and medicine")
    if inv.total_quantity < payload.quantity_consumed:
        raise HTTPException(status_code=400, detail="Consumption exceeds available total inventory")
    inv.total_quantity -= payload.quantity_consumed
    # Deduct from non-expired batches in FEFO order to keep batch totals reconciled
    remaining = payload.quantity_consumed
    fefo_batches = (
        db.query(MedicineBatch)
        .filter(
            MedicineBatch.inventory_id == inv.id,
            MedicineBatch.quantity > 0,
            MedicineBatch.expiry_date > date.today(),
        )
        .order_by(MedicineBatch.expiry_date.asc())
        .all()
    )
    for b in fefo_batches:
        if remaining <= 0:
            break
        take = min(b.quantity, remaining)
        b.quantity -= take
        remaining -= take
    entry = ConsumptionHistory(**payload.model_dump())
    db.add(entry)
    db.flush()
    log_audit(
        db,
        current_user.id,
        "CONSUMPTION_RECORDED",
        "consumption",
        entry.id,
        f"Recorded consumption of {payload.quantity_consumed} units at facility {payload.facility_id}.",
    )
    db.commit()
    db.refresh(entry)
    invalidate_expiry_cache()
    return entry
