"""Batch registry operations (extracted from the batches router)."""

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import verify_facility_access
from app.models import Inventory, MedicineBatch, User
from app.schemas import BatchCreate, BatchUpdate
from app.services.expiry_service import invalidate_expiry_cache
from app.utils.audit import log_audit


def list_batches(
    db: Session, facility_id: int | None, medicine_id: int | None, limit: int, offset: int
) -> list[MedicineBatch]:
    """Facility-scoped bounded batch list with eager-loaded relations."""
    q = (
        db.query(MedicineBatch)
        .join(Inventory)
        .options(
            joinedload(MedicineBatch.inventory).joinedload(Inventory.facility),
            joinedload(MedicineBatch.inventory).joinedload(Inventory.medicine),
        )
    )
    if facility_id is not None:
        q = q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Inventory.medicine_id == medicine_id)
    return q.order_by(MedicineBatch.expiry_date.asc()).offset(offset).limit(limit).all()


def create_batch(db: Session, payload: BatchCreate, current_user: User) -> MedicineBatch:
    """Create a batch on an inventory row of an accessible facility; audited."""
    inv = db.query(Inventory).filter(Inventory.id == payload.inventory_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found")
    verify_facility_access(current_user, inv.facility_id)
    batch = MedicineBatch(**payload.model_dump())
    db.add(batch)
    inv.total_quantity += payload.quantity
    db.flush()
    log_audit(
        db,
        current_user.id,
        "BATCH_CREATED",
        "batch",
        batch.id,
        f"Added batch {batch.batch_number} ({batch.quantity} units, exp={batch.expiry_date}).",
    )
    db.commit()
    db.refresh(batch)
    invalidate_expiry_cache()
    return batch


def get_batch(db: Session, batch_id: int) -> MedicineBatch:
    """Fetch one batch or raise 404."""
    batch = db.query(MedicineBatch).filter(MedicineBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    return batch


def update_batch(db: Session, batch_id: int, payload: BatchUpdate, current_user: User) -> MedicineBatch:
    """Update a batch in an accessible facility; audited, invalidates expiry cache."""
    batch = get_batch(db, batch_id)
    verify_facility_access(current_user, batch.inventory.facility_id)
    if payload.quantity is not None:
        delta = payload.quantity - batch.quantity
        if batch.inventory.total_quantity + delta < 0:
            raise HTTPException(status_code=400, detail="Inventory cannot become negative")
        batch.inventory.total_quantity += delta
        batch.quantity = payload.quantity
    if payload.expiry_date is not None:
        batch.expiry_date = payload.expiry_date
    if payload.storage_requirements is not None:
        batch.storage_requirements = payload.storage_requirements
    log_audit(db, current_user.id, "BATCH_UPDATED", "batch", batch.id, f"Updated batch {batch.batch_number}.")
    db.commit()
    db.refresh(batch)
    invalidate_expiry_cache()
    return batch


def delete_batch(db: Session, batch_id: int, current_user: User) -> None:
    """Delete a batch in an accessible facility; audited, invalidates expiry cache."""
    batch = get_batch(db, batch_id)
    verify_facility_access(current_user, batch.inventory.facility_id)
    batch.inventory.total_quantity = max(0, batch.inventory.total_quantity - batch.quantity)
    log_audit(db, current_user.id, "BATCH_DELETED", "batch", batch.id, f"Deleted batch {batch.batch_number}.")
    db.delete(batch)
    db.commit()
    invalidate_expiry_cache()
