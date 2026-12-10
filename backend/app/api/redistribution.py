"""
Redistribution endpoints (prefix /api/redistribution).

POST /analyze (System/Network Administrator, rate-limited) runs the
OR-Tools/FEFO optimizer and persists pending proposals; GET
recommendations lists them facility-scoped with bounded pagination.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.algorithms.optimization import estimate_transport_days, haversine_km
from app.core.permissions import ROLE_NETWORK_ADMIN, ROLE_SYSTEM_ADMIN, get_current_user, require_roles
from app.core.security import limiter
from app.database.session import get_db
from app.models import Inventory, MedicineBatch, Recommendation, User
from app.schemas import RedistributionAnalyzeRequest, RedistributionProposalOut
from app.services.intelligence_service import analyze_redistribution, get_usable_stock_map
from app.utils.audit import log_audit
from app.utils.queries import get_facility_and_medicine_maps, resolve_facility_scope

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
    medicine_id: int | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RedistributionProposalOut]:
    """GET /api/redistribution/recommendations: facility-scoped bounded list of persisted proposals."""
    facility_id = resolve_facility_scope(current_user, None)
    q = db.query(Recommendation).filter(Recommendation.recommendation_type == "redistribution")
    if facility_id is not None:
        q = q.filter(
            or_(Recommendation.facility_id == facility_id, Recommendation.source_facility_id == facility_id)
        )
    if medicine_id is not None:
        q = q.filter(Recommendation.medicine_id == medicine_id)
    recs = q.order_by(Recommendation.id.desc()).offset(offset).limit(limit).all()

    ref_date = date.today()
    fac_map, med_map = get_facility_and_medicine_maps(db)
    batch_ids = [r.batch_id for r in recs if r.batch_id is not None]
    batch_map = (
        {b.id: b for b in db.query(MedicineBatch).filter(MedicineBatch.id.in_(batch_ids)).all()}
        if batch_ids
        else {}
    )
    fac_ids = list({fid for r in recs for fid in (r.source_facility_id, r.facility_id) if fid is not None})
    med_ids = list({r.medicine_id for r in recs})
    invs = (
        db.query(Inventory)
        .filter(Inventory.facility_id.in_(fac_ids), Inventory.medicine_id.in_(med_ids))
        .all()
        if fac_ids and med_ids
        else []
    )
    inv_map = {(inv.facility_id, inv.medicine_id): inv for inv in invs}
    usable_map = get_usable_stock_map(db, invs, ref_date)

    out: list[RedistributionProposalOut] = []
    for r in recs:
        src = fac_map.get(r.source_facility_id) if r.source_facility_id else None
        dst = fac_map.get(r.facility_id)
        med = med_map.get(r.medicine_id)
        batch = batch_map.get(r.batch_id) if r.batch_id else None
        if not (src and dst and med and batch):
            continue

        src_inv = inv_map.get((src.id, med.id))
        dst_inv = inv_map.get((dst.id, med.id))
        d_before = usable_map.get(src_inv.id, 0) if src_inv else 0
        r_before = usable_map.get(dst_inv.id, 0) if dst_inv else 0
        dist_km = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
        t_days = estimate_transport_days(dist_km)
        days_exp = (batch.expiry_date - ref_date).days

        out.append(
            RedistributionProposalOut(
                id=r.id,
                source_facility_id=src.id,
                source_facility_name=src.facility_name,
                destination_facility_id=dst.id,
                destination_facility_name=dst.facility_name,
                medicine_id=med.id,
                medicine_name=med.medicine_name,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                batch_expiry_date=batch.expiry_date,
                recommended_quantity=r.recommended_quantity,
                distance_km=dist_km,
                estimated_transport_days=t_days,
                donor_stock_before=d_before,
                donor_stock_after=max(0, d_before - r.recommended_quantity),
                donor_safety_stock=med.minimum_safety_stock,
                receiver_stock_before=r_before,
                receiver_stock_after=r_before + r.recommended_quantity,
                expiry_validation=f"Valid ({days_exp}d remaining)",
                expected_benefit="Prevents shortage while preserving donor safety stock",
                validation_status="Validated" if days_exp > 7 else "Review",
                reason=r.explanation,
                priority=r.priority,
                status=r.status,
            )
        )
    return out
