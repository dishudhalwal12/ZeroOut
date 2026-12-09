from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.algorithms.expiry import classify_expiry_category
from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import Inventory, MedicineBatch, User
from app.schemas import BatchCreate, BatchOut, BatchUpdate, ExpiryBatchOut, ExpiryOverviewOut
from app.services.expiry_service import ExpiryBatchData, ExpiryOverviewPayload
from app.services.intelligence_service import get_expiry_overview, invalidate_expiry_cache
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(tags=["Batches & Expiry"])


def _serialize_batch(b: MedicineBatch) -> BatchOut:
    ref = date.today()
    return BatchOut(
        id=b.id,
        inventory_id=b.inventory_id,
        facility_id=b.inventory.facility_id,
        facility_name=b.inventory.facility.facility_name,
        medicine_id=b.inventory.medicine_id,
        medicine_name=b.inventory.medicine.medicine_name,
        batch_number=b.batch_number,
        quantity=b.quantity,
        manufacturing_date=b.manufacturing_date,
        expiry_date=b.expiry_date,
        storage_requirements=b.storage_requirements,
        days_remaining=(b.expiry_date - ref).days,
        expiry_category=classify_expiry_category(b.expiry_date, ref),
        created_at=b.created_at,
    )


@router.get("/api/batches", response_model=List[BatchOut])
def list_batches(
    facility_id: Optional[int] = Query(default=None),
    medicine_id: Optional[int] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[BatchOut]:
    facility_id = resolve_facility_scope(current_user, facility_id)

    q = (
        db.query(MedicineBatch)
        .join(Inventory)
        .options(
            joinedload(MedicineBatch.inventory).joinedload(Inventory.facility),
            joinedload(MedicineBatch.inventory).joinedload(Inventory.medicine),
        )
    )
    if facility_id is not None:
        q = q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Inventory.medicine_id == medicine_id)
    rows = q.order_by(MedicineBatch.expiry_date.asc()).offset(offset).limit(limit).all()
    return [_serialize_batch(b) for b in rows]


@router.post("/api/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> BatchOut:
    inv = db.query(Inventory).filter(Inventory.id == payload.inventory_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found")
    verify_facility_access(current_user, inv.facility_id)

    batch = MedicineBatch(**payload.model_dump())
    db.add(batch)
    inv.total_quantity += payload.quantity
    db.flush()
    log_audit(
        db,
        current_user.id,
        "BATCH_CREATED",
        "batch",
        batch.id,
        f"Added batch {batch.batch_number} ({batch.quantity} units, exp={batch.expiry_date}).",
    )
    db.commit()
    db.refresh(batch)
    invalidate_expiry_cache()
    return _serialize_batch(batch)


@router.put("/api/batches/{batch_id}", response_model=BatchOut)
def update_batch(
    batch_id: int,
    payload: BatchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> BatchOut:
    batch = db.query(MedicineBatch).filter(MedicineBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    verify_facility_access(current_user, batch.inventory.facility_id)

    if payload.quantity is not None:
        delta = payload.quantity - batch.quantity
        if batch.inventory.total_quantity + delta < 0:
            raise HTTPException(status_code=400, detail="Inventory cannot become negative")
        batch.inventory.total_quantity += delta
        batch.quantity = payload.quantity

    if payload.expiry_date is not None:
        batch.expiry_date = payload.expiry_date
    if payload.storage_requirements is not None:
        batch.storage_requirements = payload.storage_requirements

    log_audit(db, current_user.id, "BATCH_UPDATED", "batch", batch.id, f"Updated batch {batch.batch_number}.")
    db.commit()
    db.refresh(batch)
    invalidate_expiry_cache()
    return _serialize_batch(batch)


@router.delete("/api/batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> None:
    batch = db.query(MedicineBatch).filter(MedicineBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    verify_facility_access(current_user, batch.inventory.facility_id)

    batch.inventory.total_quantity = max(0, batch.inventory.total_quantity - batch.quantity)
    log_audit(db, current_user.id, "BATCH_DELETED", "batch", batch.id, f"Deleted batch {batch.batch_number}.")
    db.delete(batch)
    db.commit()
    invalidate_expiry_cache()


@router.get("/api/expiry/overview", response_model=ExpiryOverviewOut)
def expiry_overview(
    facility_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ExpiryOverviewPayload:
    facility_id = resolve_facility_scope(current_user, facility_id)
    return get_expiry_overview(db, facility_id=facility_id)


@router.get("/api/expiry/at-risk", response_model=List[ExpiryBatchOut])
def expiry_at_risk(
    facility_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[ExpiryBatchData]:
    facility_id = resolve_facility_scope(current_user, facility_id)
    return get_expiry_overview(db, facility_id=facility_id)["at_risk_batches"]
