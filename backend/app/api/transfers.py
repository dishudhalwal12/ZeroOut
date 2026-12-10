"""
Transfer lifecycle endpoints (prefix /api/transfers).

Propose/approve/reject/dispatch/receive delegate to transfer_service
(row-locked state machine); serializers batch-load facility and
medicine names so listing is not N+1.
"""


from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    is_network_wide_role,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import Facility, Medicine, MedicineBatch, Transfer, User
from app.schemas import TransferCreate, TransferOut
from app.services.transfer_service import (
    approve_transfer,
    create_transfer_proposal,
    dispatch_transfer,
    receive_transfer,
    reject_transfer,
)
from app.utils.queries import get_facility_and_medicine_maps

router = APIRouter(prefix="/api/transfers", tags=["Transfers"])


def _serialize_transfer(
    db: Session,
    t: Transfer,
    fac_map: dict[int, Facility] | None = None,
    med_map: dict[int, Medicine] | None = None,
    batch_map: dict[int, MedicineBatch] | None = None,
) -> TransferOut:
    """Serialize one transfer with batch-loaded facility/medicine/batch names."""
    if fac_map is None or med_map is None:
        fac_map, med_map = get_facility_and_medicine_maps(db)
    src = fac_map.get(t.source_facility_id)
    dst = fac_map.get(t.destination_facility_id)
    med = med_map.get(t.medicine_id)
    batch = (
        batch_map.get(t.batch_id)
        if batch_map is not None
        else db.query(MedicineBatch).filter(MedicineBatch.id == t.batch_id).first()
    )
    return TransferOut(
        id=t.id,
        source_facility_id=t.source_facility_id,
        source_facility_name=src.facility_name if src else "Unknown",
        destination_facility_id=t.destination_facility_id,
        destination_facility_name=dst.facility_name if dst else "Unknown",
        medicine_id=t.medicine_id,
        medicine_name=med.medicine_name if med else "Unknown",
        batch_id=t.batch_id,
        batch_number=batch.batch_number if batch else "Unknown",
        quantity=t.quantity,
        transportation_time_days=t.transportation_time_days,
        status=t.status,
        proposed_by=t.proposed_by,
        approved_by=t.approved_by,
        approved_at=t.approved_at,
        created_at=t.created_at,
    )


@router.get("", response_model=list[TransferOut])
def list_transfers(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TransferOut]:
    """GET /api/transfers: facility-scoped bounded list with optional status filter."""
    q = db.query(Transfer)
    if not is_network_wide_role(current_user):
        # Fail closed: facility_id None matches nothing (columns are NOT NULL).
        q = q.filter(
            (Transfer.source_facility_id == current_user.facility_id)
            | (Transfer.destination_facility_id == current_user.facility_id)
        )
    if status_filter:
        q = q.filter(Transfer.status == status_filter)
    rows = q.order_by(Transfer.id.desc()).offset(offset).limit(limit).all()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    batch_ids = list({t.batch_id for t in rows})
    batch_map = (
        {b.id: b for b in db.query(MedicineBatch).filter(MedicineBatch.id.in_(batch_ids)).all()}
        if batch_ids
        else {}
    )
    return [_serialize_transfer(db, t, fac_map, med_map, batch_map) for t in rows]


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
    # A facility-scoped user may only propose transfers out of their own facility.
    """POST /api/transfers (201): create a validated transfer proposal via transfer_service; audited."""
    verify_facility_access(current_user, payload.source_facility_id)
    t = create_transfer_proposal(
        db=db,
        source_facility_id=payload.source_facility_id,
        destination_facility_id=payload.destination_facility_id,
        medicine_id=payload.medicine_id,
        batch_id=payload.batch_id,
        quantity=payload.quantity,
        transportation_time_days=payload.transportation_time_days,
        proposed_by=current_user.id,
    )
    return _serialize_transfer(db, t)


@router.post("/{transfer_id}/approve", response_model=TransferOut)
def approve(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> TransferOut:
    """POST /api/transfers/{id}/approve (System/Network Admin): approve a proposed transfer."""
    t = approve_transfer(db, transfer_id, current_user.id)
    return _serialize_transfer(db, t)


@router.post("/{transfer_id}/reject", response_model=TransferOut)
def reject(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> TransferOut:
    """POST /api/transfers/{id}/reject (System/Network Admin): reject a proposed transfer."""
    t = reject_transfer(db, transfer_id, current_user.id)
    return _serialize_transfer(db, t)


@router.post("/{transfer_id}/dispatch", response_model=TransferOut)
def dispatch(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])),
) -> TransferOut:
    """POST /api/transfers/{id}/dispatch: dispatch an approved transfer (source-facility checked)."""
    t = dispatch_transfer(db, transfer_id, current_user.id, actor=current_user)
    return _serialize_transfer(db, t)


@router.post("/{transfer_id}/receive", response_model=TransferOut)
def receive(
    transfer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])),
) -> TransferOut:
    """POST /api/transfers/{id}/receive: confirm receipt and reconcile stock (destination-facility checked)."""
    t = receive_transfer(db, transfer_id, current_user.id, actor=current_user)
    return _serialize_transfer(db, t)
