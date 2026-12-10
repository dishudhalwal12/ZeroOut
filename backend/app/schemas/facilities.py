"""Pydantic v2 schemas for facility create/update/read contracts."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FacilityBase(BaseModel):
    """Shared facility fields (name, code, type, address, geo, capacity)."""
    facility_name: str = Field(min_length=2, max_length=150)
    facility_code: str = Field(min_length=2, max_length=50)
    facility_type: str = Field(min_length=2, max_length=80)
    address: str = Field(min_length=2, max_length=255)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    minimum_storage_capacity: int = Field(ge=0, default=1000)
    is_active: bool = True


class FacilityCreate(FacilityBase):
    """Facility creation payload."""
    pass


class FacilityUpdate(BaseModel):
    """Partial facility update payload."""
    facility_name: str | None = Field(default=None, min_length=2, max_length=150)
    facility_type: str | None = Field(default=None, min_length=2, max_length=80)
    address: str | None = Field(default=None, min_length=2, max_length=255)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    minimum_storage_capacity: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class FacilityOut(FacilityBase):
    """Serialized facility with id/timestamps."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
