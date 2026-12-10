"""
Facility endpoints (prefix /api/facilities).

Thin HTTP layer: authorization (role gates + facility scoping) and
response shaping only; all queries live in facility_service.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import (
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import Facility, User
from app.schemas import FacilityCreate, FacilityOut, FacilityUpdate
from app.services import facility_service

router = APIRouter(prefix="/api/facilities", tags=["Facilities"])


@router.get("", response_model=list[FacilityOut])
def list_facilities(
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Facility]:
    """GET /api/facilities: bounded list; facility-scoped users see only their own facility (fail-closed)."""
    return facility_service.list_facilities(db, current_user, limit, offset)


@router.post("", response_model=FacilityOut, status_code=status.HTTP_201_CREATED)
def create_facility(
    payload: FacilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> Facility:
    """POST /api/facilities (201, System/Network Admin): create a facility; audited."""
    return facility_service.create_facility(db, payload, current_user.id)


@router.get("/{facility_id}", response_model=FacilityOut)
def get_facility(
    facility_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Facility:
    """GET /api/facilities/{id}: one facility, 403 when outside the caller's scope."""
    verify_facility_access(current_user, facility_id)
    return facility_service.get_facility(db, facility_id)


@router.put("/{facility_id}", response_model=FacilityOut)
def update_facility(
    facility_id: int,
    payload: FacilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> Facility:
    """PUT /api/facilities/{id} (System/Network Admin): update a facility; audited."""
    return facility_service.update_facility(db, facility_id, payload, current_user.id)


@router.delete("/{facility_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_facility(
    facility_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> None:
    """DELETE /api/facilities/{id} (204, System Admin): delete a facility; audited."""
    facility_service.delete_facility(db, facility_id, current_user.id)
