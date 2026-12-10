"""
Medicine catalog endpoints (prefix /api/medicines).

Thin HTTP layer: role gates only; all queries live in medicine_service.
Catalog reads require authentication; create/update are gated to
System/Network Administrator and Procurement Officer, delete to
System Administrator, all audited.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import (
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
)
from app.database.session import get_db
from app.models import Medicine, User
from app.schemas import MedicineCreate, MedicineOut, MedicineUpdate
from app.services import medicine_service

router = APIRouter(prefix="/api/medicines", tags=["Medicines"])


@router.get("", response_model=list[MedicineOut])
def list_medicines(
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Medicine]:
    """GET /api/medicines: bounded catalog list for any authenticated user."""
    return medicine_service.list_medicines(db, limit, offset)


@router.post("", response_model=MedicineOut, status_code=status.HTTP_201_CREATED)
def create_medicine(
    payload: MedicineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Medicine:
    """POST /api/medicines (201): create a medicine with a validated criticality; audited."""
    return medicine_service.create_medicine(db, payload, current_user.id)


@router.put("/{medicine_id}", response_model=MedicineOut)
def update_medicine(
    medicine_id: int,
    payload: MedicineUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Medicine:
    """PUT /api/medicines/{id}: update a medicine (criticality validated); audited."""
    return medicine_service.update_medicine(db, medicine_id, payload, current_user.id)


@router.delete("/{medicine_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_medicine(
    medicine_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> None:
    """DELETE /api/medicines/{id} (204, System Admin): delete a medicine; audited."""
    medicine_service.delete_medicine(db, medicine_id, current_user.id)
