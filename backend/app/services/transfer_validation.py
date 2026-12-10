"""Manual-transfer batch validation (extracted from transfer_service).

Enforces the optimizer's safety rules on direct transfer proposals and
dispatches too: a batch may only move when it survives transit plus the
7-day usage buffer and its storage condition matches the medicine.
"""
import math
from datetime import date, timedelta

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import Facility, Medicine, MedicineBatch
from app.services._common import get_usable_stock


def _validate_batch_transferable(
    batch: MedicineBatch, medicine: Medicine | None, transportation_time_days: float, ref_date: date
) -> None:
    """Enforce the solver's expiry/storage rules on the manual transfer path too.

    A batch may only move when it survives transit plus a 7-day usage buffer and
    its storage condition matches the medicine's declared requirement.
    """
    buffer_days = math.ceil(transportation_time_days) + 7
    if batch.expiry_date <= ref_date + timedelta(days=buffer_days):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Batch expires ({batch.expiry_date}) within transit + 7-day buffer "
                f"({transportation_time_days} days transit); cannot be transferred"
            ),
        )
    if medicine is not None and batch.storage_requirements != medicine.storage_requirements:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Batch storage ({batch.storage_requirements}) does not match medicine "
                f"storage requirement ({medicine.storage_requirements})"
            ),
        )


def _validate_new_proposal(
    db: Session,
    source_facility_id: int,
    destination_facility_id: int,
    medicine_id: int,
    batch_id: int,
    quantity: int,
    transportation_time_days: float,
) -> None:
    """All create-time guards for a manual transfer proposal, in check order."""
    if source_facility_id == destination_facility_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source and destination facilities must be different",
        )
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transfer quantity must be greater than zero",
        )
    if not db.query(Facility).filter(Facility.id == destination_facility_id).first():
        raise HTTPException(status_code=422, detail="Destination facility does not exist")
    batch = db.query(MedicineBatch).filter(MedicineBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source batch not found")
    source_inv = batch.inventory
    if source_inv.facility_id != source_facility_id or source_inv.medicine_id != medicine_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch does not belong to the specified source facility and medicine",
        )
    ref_date = date.today()
    if batch.expiry_date <= ref_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot propose transfer for an expired batch",
        )
    if batch.quantity < quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient batch quantity ({batch.quantity} available, {quantity} requested)",
        )
    med = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")
    _validate_batch_transferable(batch, med, transportation_time_days, ref_date)
    usable = get_usable_stock(db, source_inv, ref_date)
    if usable - quantity < med.minimum_safety_stock:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Transfer violates donor safety stock: remaining usable ({usable - quantity}) "
                f"would fall below safety stock ({med.minimum_safety_stock})"
            ),
        )


