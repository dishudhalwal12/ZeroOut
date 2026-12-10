"""Pydantic v2 schemas for supplier, purchase-order, and recommendation contracts."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class SupplierCreate(BaseModel):
    """Supplier creation payload (lead/price/reliability/MOQ)."""
    supplier_name: str = Field(min_length=2, max_length=150)
    contact_information: str = Field(min_length=2, max_length=255)
    average_lead_time_days: int = Field(ge=1, le=180, default=7)
    price_factor: float = Field(ge=0.1, le=10.0, default=1.0)
    reliability_score: int = Field(ge=0, le=100, default=80)
    min_order_quantity: int = Field(ge=1, default=1)
    is_active: bool = True


class SupplierOut(SupplierCreate):
    """Serialized supplier with id."""
    model_config = ConfigDict(from_attributes=True)
    id: int


class PurchaseOrderCreate(BaseModel):
    """Purchase-order creation payload."""
    facility_id: int
    supplier_id: int
    medicine_id: int
    quantity: int = Field(gt=0, le=2147483647)
    order_date: date | None = None
    expected_delivery_date: date | None = None


class PurchaseOrderOut(BaseModel):
    """Serialized PO with resolved facility/supplier/medicine names."""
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
    approved_by: int | None = None
    recommendation_id: int | None = None
    estimated_cost: float | None = None
    created_at: datetime


class PurchaseOrderReceiveOut(BaseModel):
    """PO receipt result incl. quantity added to stock."""
    status: str
    purchase_order_id: int
