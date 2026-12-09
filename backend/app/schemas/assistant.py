from typing import List, Optional

from pydantic import BaseModel, Field


class AssistantChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    facility_id: Optional[int] = None


class IncomingOrderInfo(BaseModel):
    delivery_date: str
    quantity: int


class SurgeInfo(BaseModel):
    daily_demand: float
    days_of_stock: Optional[float] = None
    predicted_stockout_date: Optional[str] = None
    risk_level: str


class CriticalShortageInfo(BaseModel):
    facility: int
    facility_name: str
    medicine_name: str
    daily_demand: float
    days_of_stock: Optional[float] = None
    risk_level: str
    stockout_date: Optional[str] = None
    contributing_factors: str
    recommended_action: str
    usable_stock: int = 0
    incoming_orders: List[IncomingOrderInfo] = Field(default_factory=list)
    surge_30: Optional[SurgeInfo] = None


class ExpiringBatchInfo(BaseModel):
    batch_number: str
    facility_name: str
    medicine_name: str
    quantity: int
    days_remaining: int
    quantity_at_risk: int
    recommended_action: str = ""
    action_rationale: str = ""


class PendingRedistributionInfo(BaseModel):
    quantity: int
    priority: str
    explanation: str
    facility_id: int = 0
    facility_name: str = "Unknown"
    source_facility_id: Optional[int] = None
    source_facility_name: Optional[str] = None
    medicine_name: str = "Unknown"


class PendingProcurementInfo(BaseModel):
    facility_id: int = 0
    facility_name: str = "Unknown"
    medicine_id: int = 0
    medicine_name: str = "Unknown"
    quantity: int
    estimated_cost: Optional[float] = None
    explanation: str


class AssistantContext(BaseModel):
    """Typed, grounded context returned to the client (and the LLM prompt)."""

    critical_shortages: List[CriticalShortageInfo] = Field(default_factory=list)
    affected_facilities: List[str] = Field(default_factory=list)
    expiring_batches: List[ExpiringBatchInfo] = Field(default_factory=list)
    pending_redistributions: List[PendingRedistributionInfo] = Field(default_factory=list)
    pending_procurements: List[PendingProcurementInfo] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    answer: str
    provider: str
    supporting_data: AssistantContext
    disclaimer: str
    intent: str = "general_overview"
    matched_facility_name: Optional[str] = None
    matched_medicine_name: Optional[str] = None
