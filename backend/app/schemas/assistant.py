"""Pydantic v2 schemas for assistant request/response and grounded-evidence context."""


from pydantic import BaseModel, Field


class AssistantChatRequest(BaseModel):
    """Assistant chat request: question plus optional facility scope."""
    question: str = Field(min_length=2, max_length=1000)
    facility_id: int | None = None


class IncomingOrderInfo(BaseModel):
    """Confirmed inbound PO evidence attachable to assistant context."""
    delivery_date: str
    quantity: int


class SurgeInfo(BaseModel):
    """What-if surge projection evidence (+30% demand) in assistant context."""
    daily_demand: float
    days_of_stock: float | None = None
    predicted_stockout_date: str | None = None
    risk_level: str


class CriticalShortageInfo(BaseModel):
    """One Critical/High shortage with root-cause factors in assistant context."""
    facility: int
    facility_name: str
    medicine_name: str
    daily_demand: float
    days_of_stock: float | None = None
    risk_level: str
    stockout_date: str | None = None
    contributing_factors: str
    recommended_action: str
    usable_stock: int = 0
    incoming_orders: list[IncomingOrderInfo] = Field(default_factory=list)
    surge_30: SurgeInfo | None = None


class ExpiringBatchInfo(BaseModel):
    """One at-risk batch with its FEFO recommended action in assistant context."""
    batch_number: str
    facility_name: str
    medicine_name: str
    quantity: int
    days_remaining: int
    quantity_at_risk: int
    recommended_action: str = ""
    action_rationale: str = ""


class PendingRedistributionInfo(BaseModel):
    """One pending redistribution proposal summarized for the assistant."""
    quantity: int
    priority: str
    explanation: str
    facility_id: int = 0
    facility_name: str = "Unknown"
    source_facility_id: int | None = None
    source_facility_name: str | None = None
    medicine_name: str = "Unknown"


class PendingProcurementInfo(BaseModel):
    """One pending procurement recommendation summarized for the assistant."""
    facility_id: int = 0
    facility_name: str = "Unknown"
    medicine_id: int = 0
    medicine_name: str = "Unknown"
    quantity: int
    estimated_cost: float | None = None
    explanation: str


class AssistantContext(BaseModel):
    """Typed, grounded context returned to the client (and the LLM prompt)."""

    critical_shortages: list[CriticalShortageInfo] = Field(default_factory=list)
    affected_facilities: list[str] = Field(default_factory=list)
    expiring_batches: list[ExpiringBatchInfo] = Field(default_factory=list)
    pending_redistributions: list[PendingRedistributionInfo] = Field(default_factory=list)
    pending_procurements: list[PendingProcurementInfo] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    """Assistant response: answer, provider, structured evidence, intent, matched entities."""
    answer: str
    provider: str
    supporting_data: AssistantContext
    disclaimer: str
    intent: str = "general_overview"
    matched_facility_name: str | None = None
    matched_medicine_name: str | None = None
