from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user, verify_facility_access
from app.core.security import limiter
from app.database.session import get_db
from app.models import User
from app.schemas import SimulationRequest, SimulationResponse
from app.services.intelligence_service import run_simulation

router = APIRouter(prefix="/api/simulation", tags=["Simulation"])


@router.post("/run", response_model=SimulationResponse)
@limiter.limit("10/minute")
def simulate_scenario(
    request: Request,
    payload: SimulationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SimulationResponse:
    verify_facility_access(current_user, payload.facility_id)
    result = run_simulation(db, payload)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Inventory record not found for the selected facility and medicine",
        )
    return result
