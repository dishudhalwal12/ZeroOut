"""
Facility endpoints (prefix /api/facilities).

Listing is fail-closed for facility-scoped users; create/update are
System/Network Administrator actions and delete is System
Administrator only, each audited.
"""


from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.permissions import (
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    is_network_wide_role,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import Facility, User
from app.schemas import FacilityCreate, FacilityOut, FacilityUpdate
from app.services.intelligence_service import invalidate_expiry_cache
from app.utils.audit import log_audit

router = APIRouter(prefix="/api/facilities", tags=["Facilities"])


@router.get("", response_model=list[FacilityOut])
def list_facilities(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Facility]:
    """GET /api/facilities: bounded list; facility-scoped users see only their own facility (fail-closed)."""
    q = db.query(Facility)
    if not is_network_wide_role(current_user):
        # Fail closed: a facility-scoped user without a facility sees nothing.
        q = q.filter(Facility.id == current_user.facility_id)
    return q.order_by(Facility.id.asc()).offset(offset).limit(limit).all()


@router.post("", response_model=FacilityOut, status_code=status.HTTP_201_CREATED)
def create_facility(
    payload: FacilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> Facility:
    """POST /api/facilities (201, System/Network Admin): create a facility; audited."""
    if db.query(Facility).filter(Facility.facility_code == payload.facility_code).first():
        raise HTTPException(status_code=400, detail="Facility code already exists")
    fac = Facility(**payload.model_dump())
    db.add(fac)
    db.flush()
    log_audit(db, current_user.id, "FACILITY_CREATED", "facility", fac.id, f"Created facility {fac.facility_code}.")
    db.commit()
    db.refresh(fac)
    return fac


@router.get("/{facility_id}", response_model=FacilityOut)
def get_facility(
    facility_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Facility:
    """GET /api/facilities/{id}: one facility, 403 when outside the caller's scope."""
    verify_facility_access(current_user, facility_id)
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found")
    return fac


@router.put("/{facility_id}", response_model=FacilityOut)
def update_facility(
    facility_id: int,
    payload: FacilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> Facility:
    """PUT /api/facilities/{id} (System/Network Admin): update a facility; audited."""
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(fac, k, v)
    log_audit(db, current_user.id, "FACILITY_UPDATED", "facility", fac.id, f"Updated facility {fac.facility_code}.")
    db.commit()
    db.refresh(fac)
    invalidate_expiry_cache()
    return fac


@router.delete("/{facility_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_facility(
    facility_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> None:
    """DELETE /api/facilities/{id} (204, System Admin): delete a facility; audited."""
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found")
    log_audit(db, current_user.id, "FACILITY_DELETED", "facility", fac.id, f"Deleted facility {fac.facility_code}.")
    db.delete(fac)
    db.commit()
    invalidate_expiry_cache()
