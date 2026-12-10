"""
Inventory and consumption endpoints (prefix /api/inventory).

Thin HTTP layer: role gates + facility scoping only; queries and stock
reconciliation live in inventory_service.
"""

from datetime import date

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
from app.models import ConsumptionHistory, User
from app.schemas import (
    ConsumptionCreate,
    ConsumptionOut,
    InventoryCreate,
    InventoryOut,
    InventoryUpdate,
)
from app.services import inventory_service
from app.services._common import get_usable_stock_map
from app.services.serializers import serialize_inventory
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])

_WRITE_ROLES = [ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_FACILITY_MANAGER]


@router.get("", response_model=list[InventoryOut])
def list_inventory(
    facility_id: int | None = None,
    medicine_id: int | None = None,
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InventoryOut]:
    """GET /api/inventory: facility-scoped bounded list; usable stock via one aggregate query (no N+1)."""
    facility_id = resolve_facility_scope(current_user, facility_id)
    rows = inventory_service.list_inventory_rows(db, facility_id, medicine_id, limit, offset)
    usable_map = get_usable_stock_map(db, rows, date.today())
    return [serialize_inventory(db, r, usable_map.get(r.id, 0)) for r in rows]


@router.post("", response_model=InventoryOut, status_code=status.HTTP_201_CREATED)
def create_inventory(
    payload: InventoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> InventoryOut:
    """
    POST /api/inventory (201): create a facility-medicine inventory row
    (unique pair); audited, expiry cache invalidated.
    """
    return serialize_inventory(db, inventory_service.create_inventory(db, payload, current_user))


@router.put("/{inventory_id}", response_model=InventoryOut)
def update_inventory(
    inventory_id: int,
    payload: InventoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> InventoryOut:
    """PUT /api/inventory/{id}: update quantities in an accessible facility; audited."""
    return serialize_inventory(db, inventory_service.update_inventory(db, inventory_id, payload, current_user))


@router.get("/{inventory_id}/history", response_model=list[ConsumptionOut])
def get_inventory_history(
    inventory_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConsumptionHistory]:
    """GET /api/inventory/{id}/history: consumption history for one inventory pair, facility-checked."""
    return inventory_service.get_inventory_history(db, inventory_id, current_user)


@router.post("/consumption", response_model=ConsumptionOut, status_code=status.HTTP_201_CREATED)
def record_consumption(
    payload: ConsumptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(_WRITE_ROLES)),
) -> ConsumptionHistory:
    """POST /api/inventory/consumption (201): append a consumption record and refresh stock totals; audited."""
    return inventory_service.record_consumption(db, payload, current_user)
