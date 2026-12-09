from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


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
    default_shelf_life_days: int = Field(default=365, ge=1, le=3650)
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
    default_shelf_life_days: Optional[int] = Field(default=None, ge=1, le=3650)
    is_active: Optional[bool] = None


class MedicineOut(MedicineBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
