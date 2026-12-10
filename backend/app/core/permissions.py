"""
Authentication dependencies and facility-scoped RBAC/BOLA guards.

get_current_user resolves the cookie/Bearer JWT and enforces the
must_change_password gate; require_roles and verify_facility_access
fail closed (403) for out-of-scope callers.
"""

from collections.abc import Callable, Iterable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import get_db
from app.models import RevokedToken, User

ROLE_SYSTEM_ADMIN = "System Administrator"
ROLE_NETWORK_ADMIN = "Network Administrator"
ROLE_FACILITY_MANAGER = "Facility Manager"
ROLE_PROCUREMENT_OFFICER = "Procurement Officer"

ALL_ROLES = {
    ROLE_SYSTEM_ADMIN,
    ROLE_NETWORK_ADMIN,
    ROLE_FACILITY_MANAGER,
    ROLE_PROCUREMENT_OFFICER,
}

# auto_error=False: the browser SPA authenticates with the httpOnly
# access_token cookie; Bearer remains a fallback for API/CLI clients.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

# Routes a must_change_password user may still reach (to change the
# password or end the session); everything else is 403-gated.
_PASSWORD_CHANGE_EXEMPT_PATHS = {
    "/api/auth/me",
    "/api/auth/session",
    "/api/auth/change-password",
    "/api/auth/logout",
}


def _get_authenticated_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the current user from cookie/Bearer JWT plus active-account and revocation checks."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    effective_token = token or request.cookies.get("access_token")
    if not effective_token:
        raise credentials_exception
    payload = decode_access_token(effective_token)
    if payload is None:
        raise credentials_exception
    jti = payload.get("jti")
    if not isinstance(jti, str) or not jti:
        # Every access JWT must carry a jti (decode already enforces type);
        # typeless/jti-less tokens are never accepted.
        raise credentials_exception
    revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
    if revoked is not None:
        raise credentials_exception
    sub = payload.get("sub")
    if sub is None:
        raise credentials_exception
    try:
        user_id = int(str(sub))
    except (TypeError, ValueError):
        raise credentials_exception from None

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def get_current_user_optional(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Authenticated user or None (never raises) — for the session probe,
    which must answer 200 unauthenticated instead of a noisy 401."""
    try:
        return _get_authenticated_user(request, token, db)
    except HTTPException:
        return None


def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Required-auth dependency: 401 unauthenticated, 403 while must_change_password is set (exempt paths aside)."""
    user = _get_authenticated_user(request, token, db)
    if user.must_change_password and request.url.path not in _PASSWORD_CHANGE_EXEMPT_PATHS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required",
        )
    return user


def require_roles(allowed_roles: Iterable[str]) -> Callable[[User], User]:
    """Dependency factory returning a checker that allows only the listed roles (403 otherwise)."""
    allowed_set = set(allowed_roles)

    def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        """Role checker dependency: pass the user through iff their role is allowed."""
        if current_user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation",
            )
        return current_user

    return _role_checker


def is_network_wide_role(user: User) -> bool:
    """True for System/Network Administrator roles that see every facility."""
    return user.role in {ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER}


def verify_facility_access(user: User, facility_id: int | None) -> None:
    """Raise 403 unless the user is network-wide, facility-less users fail closed (None never matches)."""
    if is_network_wide_role(user):
        return
    if user.facility_id is None or facility_id != user.facility_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for the requested facility",
        )
