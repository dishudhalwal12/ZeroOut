"""
Batch registry and FEFO expiry endpoints (prefix /api).

Thin HTTP layer: role gates + facility scoping only; queries live in
batch_service and expiry_service.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
)
from app.database.session import get_db
from app.models import User
from app.schemas import BatchCreate, BatchOut, BatchUpdate, ExpiryBatchOut, ExpiryOverviewOut
from app.services import batch_service
from app.services.expiry_service import ExpiryBatchData, ExpiryOverviewPayload, get_expiry_overview
from app.services.serializers import serialize_batch
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api", tags=["Batches & Expiry"])


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    facility_id: int | None = None,
    medicine_id: int | None = None,
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BatchOut]:
    """GET /api/batches: facility-scoped, bounded batch list with eager-loaded relations."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    rows = batch_service.list_batches(db, facility_id, medicine_id, limit, offset)
    return [serialize_batch(b) for b in rows]


@router.post("/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> BatchOut:
    """POST /api/batches (201): create a batch on an inventory row of an accessible facility; audited."""
    return serialize_batch(batch_service.create_batch(db, payload, current_user))


@router.put("/batches/{batch_id}", response_model=BatchOut)
def update_batch(
    batch_id: int,
    payload: BatchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> BatchOut:
    """PUT /api/batches/{id}: update a batch in an accessible facility (404 when out of scope)."""
    return serialize_batch(batch_service.update_batch(db, batch_id, payload, current_user))


@router.delete("/batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> None:
    """DELETE /api/batches/{id} (204): delete a batch in an accessible facility; invalidates expiry cache."""
    batch_service.delete_batch(db, batch_id, current_user)


@router.get("/expiry/overview", response_model=ExpiryOverviewOut)
def expiry_overview(
    facility_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExpiryOverviewPayload:
    """GET /api/expiry/overview: category counts/units and at-risk batches for the caller's scope."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    return get_expiry_overview(db, facility_id=facility_id)


@router.get("/expiry/at-risk", response_model=list[ExpiryBatchOut])
def expiry_at_risk(
    facility_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ExpiryBatchData]:
    """GET /api/expiry/at-risk: at-risk FEFO rows for the caller's scope (bounded)."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    return get_expiry_overview(db, facility_id=facility_id)["at_risk_batches"]
