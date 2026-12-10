"""
Medicine catalog endpoints (prefix /api/medicines).

Catalog reads require authentication; create/update are gated to
System/Network Administrator and Procurement Officer, delete to
System Administrator, all audited.
"""


from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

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
from app.services.intelligence_service import invalidate_expiry_cache
from app.utils.audit import log_audit

router = APIRouter(prefix="/api/medicines", tags=["Medicines"])

VALID_CRITICALITY = {"Critical", "Essential", "Standard"}


@router.get("", response_model=list[MedicineOut])
def list_medicines(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Medicine]:
    """GET /api/medicines: bounded catalog list for any authenticated user."""
    return db.query(Medicine).order_by(Medicine.id.asc()).offset(offset).limit(limit).all()


@router.post("", response_model=MedicineOut, status_code=status.HTTP_201_CREATED)
def create_medicine(
    payload: MedicineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Medicine:
    """POST /api/medicines (201): create a medicine with a validated criticality; audited."""
    if payload.criticality not in VALID_CRITICALITY:
        raise HTTPException(status_code=400, detail=f"Invalid criticality. Must be one of: {sorted(VALID_CRITICALITY)}")
    if db.query(Medicine).filter(Medicine.medicine_code == payload.medicine_code).first():
        raise HTTPException(status_code=400, detail="Medicine code already exists")
    med = Medicine(**payload.model_dump())
    db.add(med)
    db.flush()
    log_audit(db, current_user.id, "MEDICINE_CREATED", "medicine", med.id, f"Added medicine {med.medicine_code}.")
    db.commit()
    db.refresh(med)
    return med


@router.put("/{medicine_id}", response_model=MedicineOut)
def update_medicine(
    medicine_id: int,
    payload: MedicineUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER])),
) -> Medicine:
    """PUT /api/medicines/{id}: update a medicine (criticality validated); audited."""
    med = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if not med:
        raise HTTPException(status_code=404, detail="Medicine not found")
    if payload.criticality is not None and payload.criticality not in VALID_CRITICALITY:
        raise HTTPException(status_code=400, detail=f"Invalid criticality. Must be one of: {sorted(VALID_CRITICALITY)}")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(med, k, v)
    log_audit(db, current_user.id, "MEDICINE_UPDATED", "medicine", med.id, f"Updated medicine {med.medicine_code}.")
    db.commit()
    db.refresh(med)
    invalidate_expiry_cache()
    return med


@router.delete("/{medicine_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_medicine(
    medicine_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> None:
    """DELETE /api/medicines/{id} (204, System Admin): delete a medicine; audited."""
    med = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if not med:
        raise HTTPException(status_code=404, detail="Medicine not found")
    log_audit(db, current_user.id, "MEDICINE_DELETED", "medicine", med.id, f"Deleted medicine {med.medicine_code}.")
    db.delete(med)
    db.commit()
    invalidate_expiry_cache()
