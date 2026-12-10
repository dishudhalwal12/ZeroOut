"""
AI Decision Intelligence endpoint (POST /api/assistant/chat).

HTTP adapter only: resolves the caller's facility scope, delegates to
services.assistant.engine.answer_assistant_query, and shapes the
grounded answer plus structured evidence for the frontend.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user
from app.core.security import limiter
from app.database.session import get_db
from app.models import User
from app.schemas import AssistantChatRequest, AssistantChatResponse
from app.services.assistant.engine import answer_assistant_query
from app.utils.queries import resolve_facility_scope

router = APIRouter(prefix="/api/assistant", tags=["AI Assistant"])


@router.post("/chat", response_model=AssistantChatResponse)
@limiter.limit("20/minute")
def chat_assistant(
    request: Request,
    payload: AssistantChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AssistantChatResponse:
    """POST /api/assistant/chat (20/min): facility-scoped grounded answer with intent + matched entities."""
    fac_id = resolve_facility_scope(current_user, payload.facility_id)
    result = answer_assistant_query(db, payload.question, facility_id=fac_id)
    return AssistantChatResponse(
        answer=result["answer"],
        provider=result["provider"],
        supporting_data=result["supporting_data"],
        disclaimer=result["disclaimer"],
        intent=result["intent"],
        matched_facility_name=result["matched_facility_name"],
        matched_medicine_name=result["matched_medicine_name"],
    )
