"""Pydantic v2 schemas for inventory, batch, expiry, and consumption contracts."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class InventoryCreate(BaseModel):
    """Inventory creation payload for a facility-medicine pair."""
    facility_id: int
    medicine_id: int
    total_quantity: int = Field(ge=0, le=2147483647)
    reserved_quantity: int = Field(ge=0, le=2147483647, default=0)


class InventoryUpdate(BaseModel):
    """Partial inventory update payload."""
    total_quantity: int | None = Field(default=None, ge=0, le=2147483647)
    reserved_quantity: int | None = Field(default=None, ge=0, le=2147483647)


class InventoryOut(BaseModel):
    """Serialized inventory row incl. computed usable stock."""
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
    """Batch creation payload on an existing inventory row."""
    inventory_id: int
    batch_number: str = Field(min_length=2, max_length=80)
    quantity: int = Field(ge=0, le=2147483647)
    manufacturing_date: date | None = None
    expiry_date: date
    storage_requirements: str = Field(default="Room Temperature (15-25C)", max_length=120)


class BatchUpdate(BaseModel):
    """Partial batch update payload."""
    quantity: int | None = Field(default=None, ge=0, le=2147483647)
    expiry_date: date | None = None
    storage_requirements: str | None = Field(default=None, max_length=120)


class BatchOut(BaseModel):
    """Serialized batch with days-remaining and expiry category."""
    id: int
    inventory_id: int
    facility_id: int
    facility_name: str
    medicine_id: int
    medicine_name: str
    batch_number: str
    quantity: int
    manufacturing_date: date | None = None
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
    """Expiry overview aggregate (counts/units per category + at-risk rows)."""
    counts: dict[str, int]
    units: dict[str, int]
    total_batches: int
    at_risk_batches: list[ExpiryBatchOut]


class ConsumptionCreate(BaseModel):
    """Consumption recording payload for one pair/day."""
    facility_id: int
    medicine_id: int
    consumption_date: date
    quantity_consumed: int = Field(gt=0, le=2147483647)


class ConsumptionOut(BaseModel):
    """Serialized consumption history record."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    medicine_id: int
    consumption_date: date
    quantity_consumed: int
