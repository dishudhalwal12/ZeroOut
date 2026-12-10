"""
Shared query helpers: facility-scope resolution and bulk
facility/medicine name maps (one query each, no N+1 in serializers).
"""


from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import is_network_wide_role
from app.models import Facility, Medicine, User


def resolve_facility_scope(user: User, requested_facility_id: int | None) -> int | None:
    """Restrict facility-scoped users to their assigned facility ID.

    Fail closed: a facility-scoped user with no assigned facility gets a 403
    instead of silently falling back to unscoped (network-wide) access.
    """
    if not is_network_wide_role(user):
        if user.facility_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: user has no assigned facility",
            )
        return user.facility_id
    return requested_facility_id


def get_facility_and_medicine_maps(db: Session) -> tuple[dict[int, Facility], dict[int, Medicine]]:
    """Load active facility and medicine lookup maps in two bulk queries to avoid N+1 lookups."""
    facilities = {f.id: f for f in db.query(Facility).all()}
    medicines = {m.id: m for m in db.query(Medicine).all()}
    return facilities, medicines
