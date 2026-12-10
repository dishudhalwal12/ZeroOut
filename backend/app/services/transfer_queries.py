"""Transfer list queries (extracted from transfer_service)."""

from sqlalchemy.orm import Session

from app.core.permissions import is_network_wide_role
from app.models import MedicineBatch, Transfer, User
from app.schemas import TransferOut
from app.services.serializers import serialize_transfer
from app.utils.queries import get_facility_and_medicine_maps


def list_transfers(
    db: Session, current_user: User, status_filter: str | None, limit: int, offset: int
) -> list[TransferOut]:
    """Facility-scoped bounded transfer list with optional status filter (serialized)."""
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
    return [serialize_transfer(db, t, fac_map, med_map, batch_map) for t in rows]
