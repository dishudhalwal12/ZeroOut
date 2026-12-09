from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.core.permissions import ROLE_SYSTEM_ADMIN

PASSWORD_MIN_LENGTH = 8
ADMIN_PASSWORD_MIN_LENGTH = 12


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    role: str
    facility_id: Optional[int] = None

    @model_validator(mode="after")
    def _admin_password_min_length(self) -> "UserCreate":
        if self.role == ROLE_SYSTEM_ADMIN and len(self.password) < ADMIN_PASSWORD_MIN_LENGTH:
            raise ValueError(
                f"System Administrator password must be at least {ADMIN_PASSWORD_MIN_LENGTH} characters"
            )
        return self


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    password: Optional[str] = Field(default=None, min_length=PASSWORD_MIN_LENGTH, max_length=128)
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
    must_change_password: bool = False
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: Optional[str] = None
    user: UserOut


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


class LogoutResponse(BaseModel):
    detail: str = "Logged out"
