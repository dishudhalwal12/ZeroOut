"""Facility catalog operations (extracted from the facilities router)."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.permissions import is_network_wide_role
from app.models import Facility, User
from app.schemas import FacilityCreate, FacilityUpdate
from app.services.expiry_service import invalidate_expiry_cache
from app.utils.audit import log_audit


def list_facilities(db: Session, current_user: User, limit: int, offset: int) -> list[Facility]:
    """Facilities visible to the caller: network-wide sees all, others fail closed to their own."""
    q = db.query(Facility)
    if not is_network_wide_role(current_user):
        q = q.filter(Facility.id == current_user.facility_id)
    return q.order_by(Facility.id.asc()).offset(offset).limit(limit).all()


def create_facility(db: Session, payload: FacilityCreate, actor_id: int) -> Facility:
    """Create a facility (unique code); audited. Raises 400 on duplicate code."""
    if db.query(Facility).filter(Facility.facility_code == payload.facility_code).first():
        raise HTTPException(status_code=400, detail="Facility code already exists")
    fac = Facility(**payload.model_dump())
    db.add(fac)
    db.flush()
    log_audit(db, actor_id, "FACILITY_CREATED", "facility", fac.id, f"Created facility {fac.facility_code}.")
    db.commit()
    db.refresh(fac)
    return fac


def get_facility(db: Session, facility_id: int) -> Facility:
    """Fetch one facility or raise 404."""
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found")
    return fac


def update_facility(db: Session, facility_id: int, payload: FacilityUpdate, actor_id: int) -> Facility:
    """Apply an update to a facility; audited and invalidates the expiry cache."""
    fac = get_facility(db, facility_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(fac, k, v)
    log_audit(db, actor_id, "FACILITY_UPDATED", "facility", fac.id, f"Updated facility {fac.facility_code}.")
    db.commit()
    db.refresh(fac)
    invalidate_expiry_cache()
    return fac


def delete_facility(db: Session, facility_id: int, actor_id: int) -> None:
    """Delete a facility; audited and invalidates the expiry cache."""
    fac = get_facility(db, facility_id)
    log_audit(db, actor_id, "FACILITY_DELETED", "facility", fac.id, f"Deleted facility {fac.facility_code}.")
    db.delete(fac)
    db.commit()
    invalidate_expiry_cache()
