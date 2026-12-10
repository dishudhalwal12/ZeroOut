"""Authentication and user-administration operations (from the auth router).

Login/refresh/logout issue httpOnly cookie tokens (Argon2id verification,
account lockout, jti rotation/revocation); demo-login is server-gated and
never issues privileged roles in production.
"""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.services.auth_helpers import (
    ACCESS_COOKIE,
    LOCKOUT_THRESHOLD,
    REFRESH_COOKIE,
    bearer_token,
    clear_auth_cookies,
    issue_tokens,
    pop_token_claims,
    want_bearer,
)
from app.core.config import get_settings
from app.core.permissions import ALL_ROLES, ROLE_SYSTEM_ADMIN
from app.core.security import DUMMY_PASSWORD_HASH, hash_password, verify_password
from app.models import Facility, RefreshToken, RevokedToken, User
from app.schemas import (
    ChangePasswordRequest,
    DemoLoginRequest,
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    TokenResponse,
    UserCreate,
    UserUpdate,
)
from app.schemas.auth import ADMIN_PASSWORD_MIN_LENGTH
from app.utils.audit import log_audit

LOCKOUT_DURATION = timedelta(minutes=15)

_DEMO_LOGIN_EMAILS = {
    "network_admin": "network@zeroout.ai",
    "system_admin": "sysadmin@zeroout.ai",
    "facility_manager": "manager.a@zeroout.ai",
    "procurement_officer": "procurement@zeroout.ai",
}


def authenticate_user(
    db: Session, request: Request, payload: LoginRequest, response: Response
) -> TokenResponse:
    """Verify Argon2id credentials with lockout/timing equalization; set auth cookies."""
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None:
        # Equalize timing so unknown emails are indistinguishable from wrong passwords.
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    now = datetime.now(UTC)
    locked_until = user.locked_until
    if locked_until is not None:
        # SQLite may return naive datetimes; normalize to aware UTC.
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)
        if locked_until > now:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
            )
    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if user.failed_login_count >= LOCKOUT_THRESHOLD:
            user.locked_until = now + LOCKOUT_DURATION
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
            )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )
    user.failed_login_count = 0
    user.locked_until = None
    result, _refresh_jti = issue_tokens(db, user, response, include_bearer=want_bearer(request))
    log_audit(db, user.id, "USER_LOGIN", "user", user.id, f"User {user.email} logged in.")
    db.commit()
    return result


def refresh_session(
    db: Session, request: Request, response: Response, payload: RefreshRequest | None
) -> TokenResponse:
    """Rotate the refresh-token jti, revoke the presented one, issue a fresh pair."""
    presented = (
        (payload.refresh_token if payload else None)
        or request.cookies.get(REFRESH_COOKIE)
        or bearer_token(request)
    )
    claims = pop_token_claims(presented, "refresh")
    if claims is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    jti = claims.get("jti")
    if not isinstance(jti, str) or not jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    stored = db.query(RefreshToken).filter(RefreshToken.jti == jti).first()
    now = datetime.now(UTC)
    if stored is None or stored.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or rotated")
    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")
    user = db.query(User).filter(User.id == stored.user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    # Rotate: revoke the presented refresh token, then issue a fresh pair.
    result, new_jti = issue_tokens(db, user, response, include_bearer=want_bearer(request))
    stored.revoked_at = now
    stored.replaced_by_jti = new_jti
    log_audit(db, user.id, "TOKEN_REFRESH", "user", user.id, f"User {user.email} refreshed session.")
    db.commit()
    return result


def logout(
    db: Session, request: Request, response: Response, payload: RefreshRequest | None
) -> LogoutResponse:
    """Revoke presented access/refresh jtis and clear cookies."""
    access_presented = request.cookies.get(ACCESS_COOKIE) or bearer_token(request)
    refresh_presented = (
        (payload.refresh_token if payload else None)
        or request.cookies.get(REFRESH_COOKIE)
        or (None if access_presented and bearer_token(request) else None)
    )
    # A Bearer token at logout is treated as the access token; a refresh
    # token presented as Bearer is also honoured via its type check below.
    now = datetime.now(UTC)
    user_id: int | None = None

    access_claims = pop_token_claims(access_presented, "access")
    if access_claims is not None:
        ajti = access_claims.get("jti")
        sub = access_claims.get("sub")
        try:
            user_id = int(str(sub)) if sub is not None else None
        except (TypeError, ValueError):
            user_id = None
        if isinstance(ajti, str) and ajti and user_id is not None:
            exp = access_claims.get("exp")
            expires_at = datetime.fromtimestamp(exp, tz=UTC) if isinstance(exp, (int, float)) else None
            existing = db.query(RevokedToken).filter(RevokedToken.jti == ajti).first()
            if existing is None:
                db.add(RevokedToken(jti=ajti, user_id=user_id, expires_at=expires_at, revoked_at=now))

    refresh_claims = pop_token_claims(refresh_presented, "refresh")
    if refresh_claims is None and bearer_token(request):
        # Bearer may carry the refresh token (CLI clients).
        refresh_claims = pop_token_claims(bearer_token(request), "refresh")
    if refresh_claims is not None:
        rjti = refresh_claims.get("jti")
        if isinstance(rjti, str) and rjti:
            stored = db.query(RefreshToken).filter(RefreshToken.jti == rjti).first()
            if stored is not None:
                user_id = stored.user_id
                if stored.revoked_at is None:
                    stored.revoked_at = now

    if user_id is not None:
        # Revoke every active refresh token for the user (all sessions).
        db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        ).update({"revoked_at": now}, synchronize_session=False)

    clear_auth_cookies(response)
    db.commit()
    return LogoutResponse(detail="Logged out")


def register_user(db: Session, payload: UserCreate, current_user: User) -> User:
    """Create a user who must change password at first login (System Administrator caller)."""
    if payload.role not in ALL_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of: {sorted(ALL_ROLES)}")
    if payload.facility_id is not None and not db.query(Facility).filter(Facility.id == payload.facility_id).first():
        raise HTTPException(status_code=422, detail="Referenced facility does not exist")
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        facility_id=payload.facility_id,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    log_audit(db, current_user.id, "USER_CREATED", "user", user.id, f"Created user {user.email} ({user.role}).")
    db.commit()
    db.refresh(user)
    return user


def demo_login(
    db: Session, request: Request, payload: DemoLoginRequest, response: Response
) -> TokenResponse:
    """Server-gated demo sandbox sign-in (no password ever reaches the browser).

    In production privileged roles are always blocked (403) and only
    facility_manager/procurement_officer may demo-login, and only when
    ALLOW_PUBLIC_DEMO_LOGIN is explicitly enabled; otherwise 404.
    """
    settings = get_settings()
    if settings.is_production and payload.role in ("system_admin", "network_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Privileged roles require credentialed authentication in production",
        )
    if payload.role not in settings.demo_roles:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    email = _DEMO_LOGIN_EMAILS[payload.role]
    user = db.query(User).filter(User.email == email).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    result, _refresh_jti = issue_tokens(db, user, response, include_bearer=want_bearer(request))
    log_audit(db, user.id, "DEMO_LOGIN", "user", user.id, f"Demo sandbox sign-in as {user.email}.")
    db.commit()
    return result


def change_password(db: Session, payload: ChangePasswordRequest, current_user: User) -> User:
    """Change own password (also the forced-change gate exit): verify current, clear must_change."""
    if current_user.role == ROLE_SYSTEM_ADMIN and len(payload.new_password) < ADMIN_PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="System Administrator password must be at least 12 characters",
        )
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    current_user.failed_login_count = 0
    current_user.locked_until = None
    log_audit(db, current_user.id, "PASSWORD_CHANGED", "user", current_user.id, "Password changed.")
    db.commit()
    db.refresh(current_user)
    return current_user


def list_users(db: Session, limit: int, offset: int) -> list[User]:
    """Bounded user list ordered by id (System Administrator gate in router)."""
    return db.query(User).order_by(User.id.asc()).offset(offset).limit(limit).all()


def update_user(db: Session, user_id: int, payload: UserUpdate, current_user: User) -> User:
    """Update role/facility/active/password fields with admin policy; audited."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.role is not None and payload.role not in ALL_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if payload.facility_id is not None and not db.query(Facility).filter(Facility.id == payload.facility_id).first():
        raise HTTPException(status_code=422, detail="Referenced facility does not exist")
    updates = payload.model_dump(exclude_unset=True)
    new_password = updates.pop("password", None)
    for field, val in updates.items():
        setattr(user, field, val)
    if new_password:
        effective_role = payload.role if payload.role is not None else user.role
        if effective_role == ROLE_SYSTEM_ADMIN and len(new_password) < 12:
            raise HTTPException(
                status_code=422,
                detail="System Administrator password must be at least 12 characters",
            )
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        user.failed_login_count = 0
        user.locked_until = None
    log_audit(db, current_user.id, "USER_UPDATED", "user", user.id, f"Updated user {user.email}.")
    db.commit()
    db.refresh(user)
    return user
