from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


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
    recommendation_id: Optional[int] = None
    estimated_cost: Optional[float] = None
    created_at: datetime
