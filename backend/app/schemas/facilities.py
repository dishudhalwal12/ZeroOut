from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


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
