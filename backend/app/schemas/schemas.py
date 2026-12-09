from datetime import date, datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth & Users ---
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4, max_length=128)


class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str
    facility_id: Optional[int] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    role: Optional[str] = None
    facility_id: Optional[int] = None
    is_active: Optional[bool] = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: str
    facility_id: Optional[int] = None
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Facilities ---
class FacilityBase(BaseModel):
    facility_name: str = Field(min_length=2, max_length=150)
    facility_code: str = Field(min_length=2, max_length=50)
    facility_type: str = Field(min_length=2, max_length=80)
    address: str = Field(min_length=2, max_length=255)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    minimum_storage_capacity: int = Field(ge=0, default=1000)
    is_active: bool = True


class FacilityCreate(FacilityBase):
    pass


class FacilityUpdate(BaseModel):
    facility_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    facility_type: Optional[str] = Field(default=None, min_length=2, max_length=80)
    address: Optional[str] = Field(default=None, min_length=2, max_length=255)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    minimum_storage_capacity: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class FacilityOut(FacilityBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


# --- Medicines ---
class MedicineBase(BaseModel):
    medicine_name: str = Field(min_length=2, max_length=150)
    generic_name: str = Field(min_length=2, max_length=150)
    medicine_code: str = Field(min_length=2, max_length=50)
    category: str = Field(min_length=2, max_length=80)
    unit: str = Field(min_length=1, max_length=40)
    criticality: str = Field(default="Essential", max_length=30)
    minimum_safety_stock: int = Field(ge=0, default=50)
    unit_price: float = Field(ge=0.0, default=10.0)
    storage_requirements: str = Field(default="Room Temperature (15-25C)", max_length=120)
    is_active: bool = True


class MedicineCreate(MedicineBase):
    pass


class MedicineUpdate(BaseModel):
    medicine_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    generic_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    category: Optional[str] = Field(default=None, min_length=2, max_length=80)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    criticality: Optional[str] = Field(default=None, max_length=30)
    minimum_safety_stock: Optional[int] = Field(default=None, ge=0)
    unit_price: Optional[float] = Field(default=None, ge=0.0)
    storage_requirements: Optional[str] = Field(default=None, max_length=120)
    is_active: Optional[bool] = None


class MedicineOut(MedicineBase):
    model_config = ConfigDict(from_attributes=True)

    id: int


# --- Inventory & Batches ---
class InventoryCreate(BaseModel):
    facility_id: int
    medicine_id: int
    total_quantity: int = Field(ge=0)
    reserved_quantity: int = Field(ge=0, default=0)


class InventoryUpdate(BaseModel):
    total_quantity: Optional[int] = Field(default=None, ge=0)
    reserved_quantity: Optional[int] = Field(default=None, ge=0)


class InventoryOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    unit: str
    criticality: str
    minimum_safety_stock: int
    total_quantity: int
    reserved_quantity: int
    available_quantity: int
    updated_at: datetime


class BatchCreate(BaseModel):
    inventory_id: int
    batch_number: str = Field(min_length=2, max_length=80)
    quantity: int = Field(ge=0)
    manufacturing_date: Optional[date] = None
    expiry_date: date
    storage_requirements: str = Field(default="Room Temperature (15-25C)", max_length=120)


class BatchUpdate(BaseModel):
    quantity: Optional[int] = Field(default=None, ge=0)
    expiry_date: Optional[date] = None
    storage_requirements: Optional[str] = Field(default=None, max_length=120)


class BatchOut(BaseModel):
    id: int
    inventory_id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    batch_number: str
    quantity: int
    manufacturing_date: Optional[date] = None
    expiry_date: date
    storage_requirements: str
    days_remaining: int
    expiry_category: str
    created_at: datetime


class ExpiryBatchOut(BaseModel):
    """One FEFO batch projection with its wastage-prevention recommendation."""

    batch_id: int
    batch_number: str
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    quantity: int
    expiry_date: date
    days_remaining: int
    expiry_category: str
    expected_consumed_before_expiry: int
    quantity_at_risk: int
    recommended_action: str
    action_rationale: str
    demand_source: str = "prediction"
    storage_requirements: str


class ExpiryOverviewOut(BaseModel):
    counts: Dict[str, int]
    units: Dict[str, int]
    total_batches: int
    at_risk_batches: List[ExpiryBatchOut]


# --- Consumption ---
class ConsumptionCreate(BaseModel):
    facility_id: int
    medicine_id: int
    consumption_date: date
    quantity_consumed: int = Field(gt=0)


class ConsumptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    medicine_id: int
    consumption_date: date
    quantity_consumed: int


# --- Suppliers & Purchase Orders ---
class SupplierCreate(BaseModel):
    supplier_name: str = Field(min_length=2, max_length=150)
    contact_information: str = Field(min_length=2, max_length=255)
    average_lead_time_days: int = Field(ge=1, le=180, default=7)
    is_active: bool = True


class SupplierOut(SupplierCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class PurchaseOrderCreate(BaseModel):
    facility_id: int
    supplier_id: int
    medicine_id: int
    quantity: int = Field(gt=0)
    order_date: Optional[date] = None
    expected_delivery_date: Optional[date] = None


class PurchaseOrderOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    supplier_id: int
    supplier_name: str
    medicine_id: int
    medicine_name: str
    quantity: int
    order_date: date
    expected_delivery_date: date
    status: str
    approved_by: Optional[int] = None
    created_at: datetime


# --- Transfers ---
class TransferCreate(BaseModel):
    source_facility_id: int
    destination_facility_id: int
    medicine_id: int
    batch_id: int
    quantity: int = Field(gt=0)
    transportation_time_days: float = Field(gt=0.0, le=30.0, default=1.0)


class TransferOut(BaseModel):
    id: int
    source_facility_id: int
    source_facility_name: str
    destination_facility_id: int
    destination_facility_name: str
    medicine_id: int
    medicine_name: str
    batch_id: int
    batch_number: str
    quantity: int
    transportation_time_days: float
    status: str
    proposed_by: Optional[int] = None
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: datetime


# --- Predictions ---
class PredictionRunRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None


class PredictionOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    available_stock: int
    safety_stock: int
    predicted_daily_demand: float
    days_of_stock: float
    predicted_stockout_date: Optional[date] = None
    risk_level: str
    model_name: str
    mae: Optional[float] = None
    rmse: Optional[float] = None
    reorder_point: float
    confidence_note: str
    contributing_factors: str
    generated_at: datetime


# --- Redistribution & Procurement ---
class RedistributionAnalyzeRequest(BaseModel):
    medicine_id: Optional[int] = None
    planning_days: int = Field(ge=7, le=90, default=14)
    weight_transport_cost: float = Field(ge=0.0, default=1.0)
    weight_unmet_demand: float = Field(ge=0.0, default=10.0)
    weight_expiry_saving: float = Field(ge=0.0, default=3.0)


class RedistributionProposalOut(BaseModel):
    id: Optional[int] = None
    source_facility_id: int
    source_facility_name: str
    destination_facility_id: int
    destination_facility_name: str
    medicine_id: int
    medicine_name: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    recommended_quantity: int
    distance_km: float
    estimated_transport_days: float
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int
    receiver_stock_before: int
    receiver_stock_after: int
    expiry_validation: str
    expected_benefit: str
    validation_status: str
    reason: str
    priority: str
    status: str = "pending"


class ProcurementAnalyzeRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    planning_period_days: int = Field(ge=7, le=180, default=30)


class ProcurementRecommendationOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    medicine_code: str
    recommended_quantity: int
    required_by_date: Optional[date] = None
    lead_time_days: int
    urgency: str
    estimated_cost: Optional[float] = None
    explanation: str
    status: str
    created_at: datetime


# --- Simulation ---
class SimulationRequest(BaseModel):
    facility_id: int
    medicine_id: int
    current_inventory_override: Optional[int] = Field(default=None, ge=0)
    daily_demand_override: Optional[float] = Field(default=None, gt=0.0)
    demand_multiplier_pct: float = Field(default=0.0, ge=-90.0, le=500.0)
    lead_time_days_override: Optional[int] = Field(default=None, ge=1, le=180)
    safety_stock_override: Optional[int] = Field(default=None, ge=0)
    expiry_days_shift: int = Field(default=0, ge=-365, le=365)


class SimulationMetrics(BaseModel):
    usable_stock: int
    daily_demand: float
    days_of_stock: float
    predicted_stockout_date: Optional[date] = None
    risk_level: str
    reorder_point: float
    recommended_procurement_qty: int
    redistribution_possible: bool
    suggested_transfer_qty: int
    suggested_donor_facility: Optional[str] = None
    expiring_within_30d_qty: int


class SimulationResponse(BaseModel):
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    original: SimulationMetrics
    simulated: SimulationMetrics
    delta_days_of_stock: float
    delta_procurement_qty: int
    summary: str


# --- AI Assistant ---
class AssistantChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    facility_id: Optional[int] = None


class AssistantChatResponse(BaseModel):
    answer: str
    provider: str
    supporting_data: Dict[str, Any]
    disclaimer: str


# --- Alerts & Audit Logs ---
class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    alert_type: str
    severity: str
    title: str
    message: str
    is_resolved: bool
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: Optional[int] = None
    action: str
    entity_type: str
    entity_id: Optional[int] = None
    description: str
    timestamp: datetime
