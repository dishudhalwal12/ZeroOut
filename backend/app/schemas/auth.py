from datetime import datetime
from typing import Literal, Optional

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

    @model_validator(mode="after")
    def _admin_password_min_length(self) -> "UserUpdate":
        # Mirrors UserCreate: assigning the System Administrator role (or
        # rotating a password while doing so) requires >= 12 characters.
        # Role-only updates without a password keep the field-level min-8
        # rule; the endpoint additionally checks the target's current role.
        if (
            self.role == ROLE_SYSTEM_ADMIN
            and self.password is not None
            and len(self.password) < ADMIN_PASSWORD_MIN_LENGTH
        ):
            raise ValueError(
                f"System Administrator password must be at least {ADMIN_PASSWORD_MIN_LENGTH} characters"
            )
        return self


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
    # Default browser flow returns only {token_type: "cookie", user} with the
    # tokens in httpOnly cookies (None fields are excluded from the JSON).
    # Bearer tokens are included only on explicit X-Token-Response: bearer.
    access_token: Optional[str] = None
    token_type: str = "cookie"
    refresh_token: Optional[str] = None
    user: UserOut


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


class SessionInfo(BaseModel):
    """Session probe response: always HTTP 200; ``demo_enabled`` reports
    whether server-gated demo sandbox login is available (ALLOW_DEMO_SEED)."""

    authenticated: bool
    user: Optional[UserOut] = None
    demo_enabled: bool = False


class DemoLoginRequest(BaseModel):
    role: Literal["network_admin", "system_admin", "facility_manager", "procurement_officer"]


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class LogoutResponse(BaseModel):
    detail: str = "Logged out"
