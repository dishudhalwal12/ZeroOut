"""Pydantic v2 schemas for transfer proposal/response contracts."""

from datetime import datetime

from pydantic import BaseModel, Field


class TransferCreate(BaseModel):
    """Transfer proposal payload (source/destination/medicine/batch/quantity)."""
    source_facility_id: int
    destination_facility_id: int
    medicine_id: int
    batch_id: int
    quantity: int = Field(gt=0, le=2147483647)
    transportation_time_days: float = Field(gt=0.0, le=30.0, default=1.0)


class TransferOut(BaseModel):
    """Serialized transfer with resolved names and lifecycle status."""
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
    proposed_by: int | None = None
    approved_by: int | None = None
    approved_at: datetime | None = None
    created_at: datetime
