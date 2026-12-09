from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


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
