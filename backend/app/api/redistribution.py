"""
Redistribution endpoints (prefix /api/redistribution).

Thin HTTP layer: role gate + audit only; optimization and persisted-proposal
listing live in redistribution_service.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.permissions import ROLE_NETWORK_ADMIN, ROLE_SYSTEM_ADMIN, get_current_user, require_roles
from app.core.security import limiter
from app.database.session import get_db
from app.models import User
from app.schemas import RedistributionAnalyzeRequest, RedistributionProposalOut
from app.services.redistribution_service import analyze_redistribution, list_persisted_proposals
from app.utils.audit import log_audit
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/redistribution", tags=["Redistribution"])


@router.post("/analyze", response_model=list[RedistributionProposalOut])
@limiter.limit("5/minute")
def run_redistribution_analysis(
    request: Request,
    payload: RedistributionAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN])),
) -> list[RedistributionProposalOut]:
    """POST /api/redistribution/analyze (5/min, System/Network Admin): optimize and persist proposals; audited."""
    proposals = analyze_redistribution(db, payload)
    log_audit(
        db,
        current_user.id,
        "REDISTRIBUTION_ANALYZED",
        "recommendation",
        None,
        f"Generated {len(proposals)} OR-Tools optimized redistribution proposals.",
    )
    db.commit()
    return proposals


@router.get("/recommendations", response_model=list[RedistributionProposalOut])
def get_redistribution_recommendations(
    medicine_id: int | None = None,
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RedistributionProposalOut]:
    """GET /api/redistribution/recommendations: facility-scoped bounded list of persisted proposals."""
    facility_id = resolve_facility_scope(current_user, None)
    return list_persisted_proposals(db, facility_id, medicine_id, limit, offset)
