"""
Inventory and consumption endpoints (prefix /api/inventory).

Inventory rows serialize usable stock (non-expired batches minus
reserved) via one aggregate query; writes are role-gated, facility-
scoped, audited, and invalidate the expiry cache.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
    verify_facility_access,
)
from app.database.session import get_db
from app.models import ConsumptionHistory, Inventory, MedicineBatch, User
from app.schemas import (
    ConsumptionCreate,
    ConsumptionOut,
    InventoryCreate,
    InventoryOut,
    InventoryUpdate,
)
from app.services.intelligence_service import (
    get_usable_stock,
    get_usable_stock_map,
    invalidate_expiry_cache,
)
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])


def _serialize_inventory(db: Session, inv: Inventory, usable: int | None = None) -> InventoryOut:
    """Serialize one inventory row with names and usable stock (computed or bulk-supplied)."""
    if usable is None:
        usable = get_usable_stock(db, inv, date.today())
    return InventoryOut(
        id=inv.id,
        facility_id=inv.facility_id,
        facility_name=inv.facility.facility_name,
        medicine_id=inv.medicine_id,
        medicine_name=inv.medicine.medicine_name,
        medicine_code=inv.medicine.medicine_code,
        unit=inv.medicine.unit,
        criticality=inv.medicine.criticality,
        minimum_safety_stock=inv.medicine.minimum_safety_stock,
        total_quantity=inv.total_quantity,
        reserved_quantity=inv.reserved_quantity,
        available_quantity=usable,
        updated_at=inv.updated_at,
    )


@router.get("", response_model=list[InventoryOut])
def list_inventory(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InventoryOut]:
    """GET /api/inventory: facility-scoped bounded list; usable stock via one aggregate query (no N+1)."""
    facility_id = resolve_facility_scope(current_user, facility_id)

    q = db.query(Inventory).options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
    if facility_id is not None:
        q = q.filter(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        q = q.filter(Inventory.medicine_id == medicine_id)
    rows = q.order_by(Inventory.id.asc()).offset(offset).limit(limit).all()
    usable_map = get_usable_stock_map(db, rows, date.today())
    return [_serialize_inventory(db, r, usable_map.get(r.id, 0)) for r in rows]


@router.post("", response_model=InventoryOut, status_code=status.HTTP_201_CREATED)
def create_inventory(
    payload: InventoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> InventoryOut:
    """
    POST /api/inventory (201): create a facility-medicine inventory row (unique pair); audited, expiry cache invalidated.
    """
    verify_facility_access(current_user, payload.facility_id)
    if payload.reserved_quantity > payload.total_quantity:
        raise HTTPException(status_code=400, detail="Reserved quantity cannot exceed total quantity")

    existing = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == payload.facility_id,
            Inventory.medicine_id == payload.medicine_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Inventory record already exists for this facility and medicine")

    inv = Inventory(**payload.model_dump())
    db.add(inv)
    db.flush()
    log_audit(
        db,
        current_user.id,
        "INVENTORY_CREATED",
        "inventory",
        inv.id,
        f"Created inventory for facility {inv.facility_id}, medicine {inv.medicine_id} (qty={inv.total_quantity}).",
    )
    db.commit()
    db.refresh(inv)
    invalidate_expiry_cache()
    return _serialize_inventory(db, inv)


@router.put("/{inventory_id}", response_model=InventoryOut)
def update_inventory(
    inventory_id: int,
    payload: InventoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> InventoryOut:
    """PUT /api/inventory/{id}: update quantities in an accessible facility; audited."""
    inv = db.query(Inventory).filter(Inventory.id == inventory_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found")
    verify_facility_access(current_user, inv.facility_id)

    new_total = payload.total_quantity if payload.total_quantity is not None else inv.total_quantity
    new_reserved = payload.reserved_quantity if payload.reserved_quantity is not None else inv.reserved_quantity
    if new_total < 0 or new_reserved < 0:
        raise HTTPException(status_code=400, detail="Quantities cannot be negative")
    if new_reserved > new_total:
        raise HTTPException(status_code=400, detail="Reserved quantity cannot exceed total quantity")

    delta = new_total - inv.total_quantity
    if delta > 0:
        latest_batch = (
            db.query(MedicineBatch)
            .filter(MedicineBatch.inventory_id == inv.id, MedicineBatch.expiry_date > date.today())
            .order_by(MedicineBatch.expiry_date.desc())
            .first()
        )
        if latest_batch:
            latest_batch.quantity += delta
        else:
            db.add(
                MedicineBatch(
                    inventory_id=inv.id,
                    batch_number=f"ADJ-{inv.id}-{date.today().strftime('%Y%m%d')}",
                    quantity=delta,
                    manufacturing_date=date.today(),
                    expiry_date=date.today() + timedelta(days=180),
                    storage_requirements=inv.medicine.storage_requirements,
                )
            )
    elif delta < 0:
        to_deduct = abs(delta)
        batches = (
            db.query(MedicineBatch)
            .filter(MedicineBatch.inventory_id == inv.id, MedicineBatch.quantity > 0)
            .order_by(MedicineBatch.expiry_date.asc())
            .all()
        )
        for b in batches:
            if to_deduct <= 0:
                break
            take = min(b.quantity, to_deduct)
            b.quantity -= take
            to_deduct -= take

    inv.total_quantity = new_total
    inv.reserved_quantity = new_reserved
    log_audit(
        db,
        current_user.id,
        "INVENTORY_UPDATED",
        "inventory",
        inv.id,
        f"Updated inventory #{inv.id}: total={new_total}, reserved={new_reserved}.",
    )
    db.commit()
    db.refresh(inv)
    invalidate_expiry_cache()
    return _serialize_inventory(db, inv)


@router.get("/{inventory_id}/history", response_model=list[ConsumptionOut])
def get_inventory_history(
    inventory_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConsumptionHistory]:
    """GET /api/inventory/{id}/history: consumption history for one inventory pair, facility-checked."""
    inv = db.query(Inventory).filter(Inventory.id == inventory_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found")
    verify_facility_access(current_user, inv.facility_id)

    return (
        db.query(ConsumptionHistory)
        .filter(
            ConsumptionHistory.facility_id == inv.facility_id,
            ConsumptionHistory.medicine_id == inv.medicine_id,
        )
        .order_by(ConsumptionHistory.consumption_date.desc())
        .limit(90)
        .all()
    )


@router.post("/consumption", response_model=ConsumptionOut, status_code=status.HTTP_201_CREATED)
def record_consumption(
    payload: ConsumptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER])
    ),
) -> ConsumptionHistory:
    """POST /api/inventory/consumption (201): append a consumption record and refresh stock totals; audited."""
    verify_facility_access(current_user, payload.facility_id)
    inv = (
        db.query(Inventory)
        .filter(
            Inventory.facility_id == payload.facility_id,
            Inventory.medicine_id == payload.medicine_id,
        )
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Inventory record not found for the selected facility and medicine")
    if inv:
        if inv.total_quantity < payload.quantity_consumed:
            raise HTTPException(status_code=400, detail="Consumption exceeds available total inventory")
        inv.total_quantity -= payload.quantity_consumed

        # Deduct from non-expired batches in FEFO order to keep batch totals reconciled
        remaining = payload.quantity_consumed
        fefo_batches = (
            db.query(MedicineBatch)
            .filter(
                MedicineBatch.inventory_id == inv.id,
                MedicineBatch.quantity > 0,
                MedicineBatch.expiry_date > date.today(),
            )
            .order_by(MedicineBatch.expiry_date.asc())
            .all()
        )
        for b in fefo_batches:
            if remaining <= 0:
                break
            take = min(b.quantity, remaining)
            b.quantity -= take
            remaining -= take

    entry = ConsumptionHistory(**payload.model_dump())
    db.add(entry)
    db.flush()
    log_audit(
        db,
        current_user.id,
        "CONSUMPTION_RECORDED",
        "consumption",
        entry.id,
        f"Recorded consumption of {payload.quantity_consumed} units at facility {payload.facility_id}.",
    )
    db.commit()
    db.refresh(entry)
    invalidate_expiry_cache()
    return entry
