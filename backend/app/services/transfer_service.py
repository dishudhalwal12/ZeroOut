"""
Transfer state machine with atomic stock reconciliation.

propose -> approve/reject -> dispatch -> receive, each transition
guarded by status checks and SELECT ... FOR UPDATE row locks on
Transfer/Inventory/MedicineBatch; invalid transitions raise 409 /
422-style domain errors, never partial writes.
"""

from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import verify_facility_access
from app.models import Inventory, Medicine, MedicineBatch, Transfer, User
from app.services._common import get_usable_stock
from app.services.expiry_service import invalidate_expiry_cache
from app.services.transfer_validation import _validate_batch_transferable, _validate_new_proposal
from app.utils.audit import log_audit


def create_transfer_proposal(
    db: Session,
    source_facility_id: int,
    destination_facility_id: int,
    medicine_id: int,
    batch_id: int,
    quantity: int,
    transportation_time_days: float,
    proposed_by: int,
) -> Transfer:
    """
    Validate and persist a proposed transfer (row-locked).

    Enforces storage compatibility (can_store), donor safety buffer, batch
    quantity, and expiry > transit + 7d before inserting status=proposed.
    Direct proposals skip the optimizer but never its safety rules.
    """
    _validate_new_proposal(
        db, source_facility_id, destination_facility_id, medicine_id, batch_id, quantity, transportation_time_days
    )
    transfer = Transfer(
        source_facility_id=source_facility_id,
        destination_facility_id=destination_facility_id,
        medicine_id=medicine_id,
        batch_id=batch_id,
        quantity=quantity,
        transportation_time_days=transportation_time_days,
        status="proposed",
        proposed_by=proposed_by,
    )
    db.add(transfer)
    db.flush()
    log_audit(
        db,
        user_id=proposed_by,
        action="TRANSFER_PROPOSED",
        entity_type="transfer",
        entity_id=transfer.id,
        description=(
            f"Proposed transfer of {quantity} units of medicine {medicine_id} "
            f"from facility {source_facility_id} to {destination_facility_id}."
        ),
    )
    db.commit()
    db.refresh(transfer)
    invalidate_expiry_cache()
    return transfer


def approve_transfer(db: Session, transfer_id: int, approver_id: int) -> Transfer:
    """Transition proposed -> approved under row lock; 404 unknown id, 409 wrong status."""
    transfer = db.query(Transfer).filter(Transfer.id == transfer_id).with_for_update().first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found")
    if transfer.status != "proposed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Transfer cannot be approved from status '{transfer.status}'",
        )

    # Lock in deterministic order (Transfer -> Inventory -> MedicineBatch) so
    # concurrent approve/dispatch/reject paths cannot deadlock or lose updates.
    peek = db.query(MedicineBatch).filter(MedicineBatch.id == transfer.batch_id).first()
    if not peek or peek.expiry_date <= date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch is expired or unavailable",
        )
    source_inv = (
        db.query(Inventory)
        .filter(Inventory.id == peek.inventory_id)
        .order_by(Inventory.id.asc())
        .with_for_update()
        .first()
    )
    batch = (
        db.query(MedicineBatch)
        .filter(MedicineBatch.id == transfer.batch_id)
        .order_by(MedicineBatch.id.asc())
        .with_for_update()
        .first()
    )
    if not batch or batch.quantity < transfer.quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient batch quantity for approval",
        )
    med = db.query(Medicine).filter(Medicine.id == transfer.medicine_id).first()
    if med is None or source_inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine or source inventory not found")
    usable = get_usable_stock(db, source_inv, date.today())
    if usable - transfer.quantity < med.minimum_safety_stock:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Approval would violate donor facility minimum safety stock",
        )

    # Atomic reservation
    source_inv.reserved_quantity += transfer.quantity
    transfer.status = "approved"
    transfer.approved_by = approver_id
    transfer.approved_at = datetime.now(UTC)

    log_audit(
        db,
        user_id=approver_id,
        action="TRANSFER_APPROVED",
        entity_type="transfer",
        entity_id=transfer.id,
        description=f"Approved transfer #{transfer.id} ({transfer.quantity} units, batch {batch.batch_number}).",
    )
    db.commit()
    db.refresh(transfer)
    invalidate_expiry_cache()
    return transfer


def reject_transfer(db: Session, transfer_id: int, user_id: int) -> Transfer:
    """Transition proposed -> rejected under row lock; audited by the caller-facing service."""
    transfer = db.query(Transfer).filter(Transfer.id == transfer_id).with_for_update().first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found")
    if transfer.status not in ("proposed", "approved"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reject transfer in status '{transfer.status}'",
        )

    if transfer.status == "approved":
        peek = db.query(MedicineBatch).filter(MedicineBatch.id == transfer.batch_id).first()
        if peek:
            source_inv = (
                db.query(Inventory)
                .filter(Inventory.id == peek.inventory_id)
                .order_by(Inventory.id.asc())
                .with_for_update()
                .first()
            )
            if source_inv:
                source_inv.reserved_quantity = max(0, source_inv.reserved_quantity - transfer.quantity)

    transfer.status = "rejected"
    log_audit(
        db,
        user_id=user_id,
        action="TRANSFER_REJECTED",
        entity_type="transfer",
        entity_id=transfer.id,
        description=f"Rejected transfer #{transfer.id}.",
    )
    db.commit()
    db.refresh(transfer)
    invalidate_expiry_cache()
    return transfer


def dispatch_transfer(db: Session, transfer_id: int, user_id: int, actor: User | None = None) -> Transfer:
    """
    Transition approved -> in_transit under row locks, re-validating the
    batch (quantity/expiry/storage) at dispatch time; 409 on stale state.
    """
    transfer = db.query(Transfer).filter(Transfer.id == transfer_id).with_for_update().first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found")
    if actor is not None:
        verify_facility_access(actor, transfer.source_facility_id)
    if transfer.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only approved transfers can be dispatched",
        )

    # Lock in deterministic order (Transfer -> Inventory -> MedicineBatch)
    # before decrementing any stock counters.
    peek = db.query(MedicineBatch).filter(MedicineBatch.id == transfer.batch_id).first()
    if not peek:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Insufficient batch stock to dispatch")
    source_inv = (
        db.query(Inventory)
        .filter(Inventory.id == peek.inventory_id)
        .order_by(Inventory.id.asc())
        .with_for_update()
        .first()
    )
    batch = (
        db.query(MedicineBatch)
        .filter(MedicineBatch.id == transfer.batch_id)
        .order_by(MedicineBatch.id.asc())
        .with_for_update()
        .first()
    )
    if not batch or batch.quantity < transfer.quantity:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Insufficient batch stock to dispatch")
    _med = db.query(Medicine).filter(Medicine.id == transfer.medicine_id).first()
    _validate_batch_transferable(batch, _med, transfer.transportation_time_days, date.today())

    if source_inv is None or source_inv.total_quantity < transfer.quantity:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Insufficient total inventory to dispatch")

    batch.quantity -= transfer.quantity
    source_inv.total_quantity -= transfer.quantity
    source_inv.reserved_quantity = max(0, source_inv.reserved_quantity - transfer.quantity)
    transfer.status = "in_transit"

    log_audit(
        db,
        user_id=user_id,
        action="TRANSFER_DISPATCHED",
        entity_type="transfer",
        entity_id=transfer.id,
        description=(
            f"Dispatched transfer #{transfer.id} ({transfer.quantity} units "
            f"deducted from facility {source_inv.facility_id})."
        ),
    )
    db.commit()
    db.refresh(transfer)
    invalidate_expiry_cache()
    return transfer


def _lock_destination_inventory(db: Session, transfer: Transfer) -> Inventory:
    """Lock (creating if absent) the destination inventory row for a receipt."""
    dest_inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == transfer.destination_facility_id,
            Inventory.medicine_id == transfer.medicine_id,
        )
        .order_by(Inventory.id.asc())
        .with_for_update()
        .first()
    )
    if not dest_inv:
        dest_inv = Inventory(
            facility_id=transfer.destination_facility_id,
            medicine_id=transfer.medicine_id,
            total_quantity=0,
            reserved_quantity=0,
        )
        db.add(dest_inv)
        db.flush()
    return dest_inv


def _credit_destination_batch(
    db: Session, dest_inv: Inventory, source_batch: MedicineBatch | None, transfer: Transfer
) -> None:
    """Merge into the same-number/same-expiry destination batch, else create it (FEFO)."""
    dest_inv.total_quantity += transfer.quantity
    batch_num = source_batch.batch_number if source_batch else f"TRF-{transfer.id}"
    # Merge only into a batch with the same number AND expiry date; a same-name
    # batch expiring on a different date must stay a separate FEFO batch.
    dest_batch = None
    if source_batch is not None:
        dest_batch = (
            db.query(MedicineBatch)
            .filter(
                MedicineBatch.inventory_id == dest_inv.id,
                MedicineBatch.batch_number == batch_num,
                MedicineBatch.expiry_date == source_batch.expiry_date,
            )
            .order_by(MedicineBatch.id.asc())
            .with_for_update()
            .first()
        )
    if dest_batch:
        dest_batch.quantity += transfer.quantity
    else:
        dest_batch = MedicineBatch(
            inventory_id=dest_inv.id,
            batch_number=batch_num,
            quantity=transfer.quantity,
            manufacturing_date=source_batch.manufacturing_date if source_batch else None,
            expiry_date=source_batch.expiry_date if source_batch else date.today(),
            storage_requirements=source_batch.storage_requirements if source_batch else "Room Temperature (15-25C)",
        )
        db.add(dest_batch)


def receive_transfer(db: Session, transfer_id: int, user_id: int, actor: User | None = None) -> Transfer:
    """
    Transition in_transit -> completed under row locks and atomically move
    quantity between source/destination inventory + batches (destination
    batch created by FEFO when absent); 409 on stale state.
    """
    transfer = db.query(Transfer).filter(Transfer.id == transfer_id).with_for_update().first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found")
    if actor is not None:
        verify_facility_access(actor, transfer.destination_facility_id)
    if transfer.status != "in_transit":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only in-transit transfers can be received",
        )

    source_batch = db.query(MedicineBatch).filter(MedicineBatch.id == transfer.batch_id).first()
    # Lock in deterministic order (Transfer -> Inventory -> MedicineBatch)
    # before crediting destination stock.
    dest_inv = _lock_destination_inventory(db, transfer)
    _credit_destination_batch(db, dest_inv, source_batch, transfer)

    transfer.status = "completed"
    log_audit(
        db,
        user_id=user_id,
        action="TRANSFER_COMPLETED",
        entity_type="transfer",
        entity_id=transfer.id,
        description=(
            f"Received transfer #{transfer.id} ({transfer.quantity} units "
            f"added to facility {dest_inv.facility_id})."
        ),
    )
    db.commit()
    db.refresh(transfer)
    invalidate_expiry_cache()
    return transfer


