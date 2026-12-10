"""Pydantic v2 schemas for credentials, user administration, and token responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.core.permissions import ROLE_SYSTEM_ADMIN

PASSWORD_MIN_LENGTH = 8
ADMIN_PASSWORD_MIN_LENGTH = 12


class LoginRequest(BaseModel):
    """Email + password credentials for POST /api/auth/login."""
    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class UserCreate(BaseModel):
    """User registration payload (System Administrator password floor enforced)."""
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    role: str = Field(max_length=50)
    facility_id: int | None = None

    @model_validator(mode="after")
    def _admin_password_min_length(self) -> "UserCreate":
        """System Administrator accounts require a >=12-char password (others >=8 via field min_length)."""
        if self.role == ROLE_SYSTEM_ADMIN and len(self.password) < ADMIN_PASSWORD_MIN_LENGTH:
            raise ValueError(
                f"System Administrator password must be at least {ADMIN_PASSWORD_MIN_LENGTH} characters"
            )
        return self


class UserUpdate(BaseModel):
    """Partial user update payload (role/facility/password/active)."""
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=PASSWORD_MIN_LENGTH, max_length=128)
    role: str | None = Field(default=None, max_length=50)
    facility_id: int | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _admin_password_min_length(self) -> "UserUpdate":
        """System Administrator role assignment with a password requires >=12 chars."""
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
    """Public user serialization (never includes the password hash)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: str
    facility_id: int | None = None
    is_active: bool
    must_change_password: bool = False
    created_at: datetime


class TokenResponse(BaseModel):
    # Default browser flow returns only {token_type: "cookie", user} with the
    # tokens in httpOnly cookies (None fields are excluded from the JSON).
    # Bearer tokens are included only on explicit X-Token-Response: bearer.
    """Login/refresh result; bearer fields only when explicitly opted in."""
    access_token: str | None = None
    token_type: str = "cookie"
    refresh_token: str | None = None
    user: UserOut


class RefreshRequest(BaseModel):
    """Optional refresh-token payload (cookie transport is the norm)."""
    refresh_token: str | None = Field(default=None, max_length=4096)


class SessionInfo(BaseModel):
    """Session probe response: always HTTP 200; ``demo_enabled`` reports
    whether any server-gated demo sandbox login is available, and
    ``demo_roles`` lists exactly the roles permitted for demo-login."""

    authenticated: bool
    user: UserOut | None = None
    demo_enabled: bool = False
    demo_roles: list[str] = Field(default_factory=list)


class DemoLoginRequest(BaseModel):
    """Demo-role sign-in request for the server-gated demo-login endpoint."""
    role: Literal["network_admin", "system_admin", "facility_manager", "procurement_officer"]


class ChangePasswordRequest(BaseModel):
    """Current + new password for the forced-change flow."""
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class LogoutResponse(BaseModel):
    """Logout acknowledgement payload."""
    detail: str = "Logged out"
