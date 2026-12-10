"""
Transfer lifecycle endpoints (prefix /api/transfers).

Thin HTTP layer: role gates + facility checks only; the row-locked state
machine lives in transfer_service and serialization in serializers.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import User
from app.schemas import TransferCreate, TransferOut
from app.services import transfer_queries, transfer_service
from app.services.serializers import serialize_transfer

router = APIRouter(prefix="/api/transfers", tags=["Transfers"])


@router.get("", response_model=list[TransferOut])
def list_transfers(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TransferOut]:
    """GET /api/transfers: facility-scoped bounded list with optional status filter."""
    return transfer_queries.list_transfers(db, current_user, status_filter, limit, offset)


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def propose_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles(
            [
                ROLE_SYSTEM_ADMIN,
                ROLE_NETWORK_ADMIN,
                ROLE_FACILITY_MANAGER,
                ROLE_PROCUREMENT_OFFICER,
            ]
        )
    ),
) -> TransferOut:
    """POST /api/transfers (201): create a validated transfer proposal via transfer_service; audited."""
    # A facility-scoped user may only propose transfers out of their own facility.
    verify_facility_access(current_user, payload.source_facility_id)
    t = transfer_service.create_transfer_proposal(
        db=db,
        source_facility_id=payload.source_facility_id,
        destination_facility_id=payload.destination_facility_id,
        medicine_id=payload.medicine_id,
        batch_id=payload.batch_id,
        quantity=payload.quantity,
        transportation_time_days=payload.transportation_time_days,
        proposed_by=current_user.id,
    )
    return serialize_transfer(db, t)


@router.post("/{transfer_id}/approve", response_model=TransferOut)
def approve(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> TransferOut:
    """POST /api/transfers/{id}/approve (System/Network Admin): approve a proposed transfer."""
    return serialize_transfer(db, transfer_service.approve_transfer(db, transfer_id, current_user.id))


@router.post("/{transfer_id}/reject", response_model=TransferOut)
def reject(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> TransferOut:
    """POST /api/transfers/{id}/reject (System/Network Admin): reject a proposed transfer."""
    return serialize_transfer(db, transfer_service.reject_transfer(db, transfer_id, current_user.id))


@router.post("/{transfer_id}/dispatch", response_model=TransferOut)
def dispatch(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])),
) -> TransferOut:
    """POST /api/transfers/{id}/dispatch: dispatch an approved transfer (source-facility checked)."""
    t = transfer_service.dispatch_transfer(db, transfer_id, current_user.id, actor=current_user)
    return serialize_transfer(db, t)


@router.post("/{transfer_id}/receive", response_model=TransferOut)
def receive(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])),
) -> TransferOut:
    """POST /api/transfers/{id}/receive: confirm receipt and reconcile stock (destination-facility checked)."""
    t = transfer_service.receive_transfer(db, transfer_id, current_user.id, actor=current_user)
    return serialize_transfer(db, t)
