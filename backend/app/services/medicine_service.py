"""Medicine catalog operations (extracted from the medicines router)."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Medicine
from app.schemas import MedicineCreate, MedicineUpdate
from app.services.expiry_service import invalidate_expiry_cache
from app.utils.audit import log_audit

VALID_CRITICALITY = {"Critical", "Essential", "Standard"}


def _validate_criticality(criticality: str) -> None:
    """Raise 400 unless criticality is one of the catalog values."""
    if criticality not in VALID_CRITICALITY:
        raise HTTPException(status_code=400, detail=f"Invalid criticality. Must be one of: {sorted(VALID_CRITICALITY)}")


def list_medicines(db: Session, limit: int, offset: int) -> list[Medicine]:
    """Bounded medicine catalog list ordered by id."""
    return db.query(Medicine).order_by(Medicine.id.asc()).offset(offset).limit(limit).all()


def create_medicine(db: Session, payload: MedicineCreate, actor_id: int) -> Medicine:
    """Create a medicine (validated criticality, unique code); audited."""
    _validate_criticality(payload.criticality)
    if db.query(Medicine).filter(Medicine.medicine_code == payload.medicine_code).first():
        raise HTTPException(status_code=400, detail="Medicine code already exists")
    med = Medicine(**payload.model_dump())
    db.add(med)
    db.flush()
    log_audit(db, actor_id, "MEDICINE_CREATED", "medicine", med.id, f"Added medicine {med.medicine_code}.")
    db.commit()
    db.refresh(med)
    return med


def get_medicine(db: Session, medicine_id: int) -> Medicine:
    """Fetch one medicine or raise 404."""
    med = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if not med:
        raise HTTPException(status_code=404, detail="Medicine not found")
    return med


def update_medicine(db: Session, medicine_id: int, payload: MedicineUpdate, actor_id: int) -> Medicine:
    """Apply an update (validated criticality); audited, invalidates expiry cache."""
    med = get_medicine(db, medicine_id)
    if payload.criticality is not None:
        _validate_criticality(payload.criticality)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(med, k, v)
    log_audit(db, actor_id, "MEDICINE_UPDATED", "medicine", med.id, f"Updated medicine {med.medicine_code}.")
    db.commit()
    db.refresh(med)
    invalidate_expiry_cache()
    return med


def delete_medicine(db: Session, medicine_id: int, actor_id: int) -> None:
    """Delete a medicine; audited and invalidates the expiry cache."""
    med = get_medicine(db, medicine_id)
    log_audit(db, actor_id, "MEDICINE_DELETED", "medicine", med.id, f"Deleted medicine {med.medicine_code}.")
    db.delete(med)
    db.commit()
    invalidate_expiry_cache()
