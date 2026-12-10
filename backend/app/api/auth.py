"""
Authentication and user-administration endpoints.

Thin HTTP layer: route/limiter wiring and role gates only; credential
verification, token rotation/revocation, and user administration live
in auth_service. Demo-login is server-gated and never issues privileged
roles in production.
"""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import Limit200, Offset
from app.core.config import get_settings
from app.core.permissions import (
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    get_current_user_optional,
    require_roles,
)
from app.core.security import limiter
from app.database.session import get_db
from app.models import User
from app.schemas import (
    ChangePasswordRequest,
    DemoLoginRequest,
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    SessionInfo,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import auth_service

router = APIRouter(prefix="/api", tags=["Authentication & Users"])


@router.post("/auth/login", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("15/minute")
def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """POST /api/auth/login (15/min): verify Argon2id credentials with lockout/timing equalization; set auth cookies."""
    return auth_service.authenticate_user(db, request, payload, response)


@router.post("/auth/refresh", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("30/minute")
def refresh_session(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """POST /api/auth/refresh (30/min): rotate the refresh-token jti, revoke the presented one, issue a fresh pair."""
    return auth_service.refresh_session(db, request, response, payload)


@router.post("/auth/logout", response_model=LogoutResponse)
@limiter.limit("30/minute")
def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """POST /api/auth/logout (30/min): revoke presented access/refresh jtis and clear cookies."""
    return auth_service.logout(db, request, response, payload)


@router.post("/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> User:
    """POST /api/auth/register (System Administrator, 201): create a user who must change password at first login."""
    return auth_service.register_user(db, payload, current_user)


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    """GET /api/auth/me: the authenticated user's own profile."""
    return current_user


@router.get("/auth/session", response_model=SessionInfo)
@limiter.limit("60/minute")
def get_session(request: Request, user: User | None = Depends(get_current_user_optional)) -> SessionInfo:
    """Session probe for the SPA: always HTTP 200 (never a noisy 401 on
    /login), derives identity solely from the httpOnly cookie server-side.
    ``demo_enabled`` gates the demo sandbox quick-entry buttons."""
    settings = get_settings()
    roles = settings.demo_roles
    if user is None:
        return SessionInfo(authenticated=False, user=None, demo_enabled=bool(roles), demo_roles=roles)
    return SessionInfo(
        authenticated=True,
        user=UserOut.model_validate(user),
        demo_enabled=bool(roles),
        demo_roles=roles,
    )


@router.post("/auth/demo-login", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("15/minute")
def demo_login(
    request: Request,
    payload: DemoLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Server-gated demo sandbox sign-in: issues the standard httpOnly
    cookie pair for a seeded demo role with no password ever reaching the
    browser. In production privileged roles are always blocked (403) and
    only facility_manager/procurement_officer may demo-login, and only
    when ALLOW_PUBLIC_DEMO_LOGIN is explicitly enabled; otherwise 404."""
    return auth_service.demo_login(db, request, payload, response)


@router.post("/auth/change-password", response_model=UserOut)
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Change own password (also the forced-change gate exit): verifies the
    current password, clears must_change_password on success."""
    return auth_service.change_password(db, payload, current_user)


@router.get("/users", response_model=list[UserOut])
def list_users(
    limit: Limit200 = 200,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> list[User]:
    """GET /api/users (System Administrator): bounded user list."""
    return auth_service.list_users(db, limit, offset)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> User:
    """PUT /api/users/{id} (System Administrator): update role/facility/active/password fields with admin policy."""
    return auth_service.update_user(db, user_id, payload, current_user)
