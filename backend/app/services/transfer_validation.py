"""Manual-transfer batch validation (extracted from transfer_service).

Enforces the optimizer's safety rules on direct transfer proposals and
dispatches too: a batch may only move when it survives transit plus the
7-day usage buffer and its storage condition matches the medicine.
"""
import math
from datetime import date, timedelta

from fastapi import HTTPException, status

from app.models import Medicine, MedicineBatch


def _validate_batch_transferable(batch: MedicineBatch, medicine: Medicine | None, transportation_time_days: float, ref_date: date) -> None:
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

