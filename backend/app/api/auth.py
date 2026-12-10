from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import (
    ALL_ROLES,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    get_current_user_optional,
    require_roles,
)
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    limiter,
    verify_password,
)
from app.database.session import get_db
from app.models import Facility, RefreshToken, RevokedToken, User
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
from app.schemas.auth import ADMIN_PASSWORD_MIN_LENGTH
from app.utils.audit import log_audit

router = APIRouter(tags=["Authentication & Users"])

LOCKOUT_THRESHOLD = 5
LOCKOUT_DURATION = timedelta(minutes=15)
ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    # Only httpOnly credential cookies exist: no JS-readable session hint.
    # The SPA discovers the session via GET /api/auth/session (always 200).
    response.set_cookie(
        ACCESS_COOKIE,
        access_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path="/api/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(ACCESS_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax")
    response.delete_cookie(
        REFRESH_COOKIE, path="/api/auth", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )


def _want_bearer(request: Request) -> bool:
    return request.headers.get("X-Token-Response", "").strip().lower() == "bearer"


def _issue_tokens(
    db: Session, user: User, response: Response, include_bearer: bool = False
) -> tuple[TokenResponse, str]:
    access_token, _access_jti, _access_exp = create_access_token(
        {"sub": str(user.id), "role": user.role}
    )
    refresh_token, refresh_jti, refresh_exp = create_refresh_token(
        {"sub": str(user.id), "role": user.role}
    )
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=refresh_jti,
            expires_at=refresh_exp,
            revoked_at=None,
        )
    )
    db.flush()
    _set_auth_cookies(response, access_token, refresh_token)
    if include_bearer:
        return (
            TokenResponse(
                access_token=access_token,
                token_type="bearer",
                refresh_token=refresh_token,
                user=UserOut.model_validate(user),
            ),
            refresh_jti,
        )
    # Default browser flow: tokens live only in httpOnly cookies; the JSON
    # body carries {token_type: "cookie", user} (None fields excluded).
    return TokenResponse(user=UserOut.model_validate(user)), refresh_jti


def _bearer_token(request: Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def _pop_token_claims(token: Optional[str], expected_type: str) -> dict[str, object] | None:
    if not token:
        return None
    return decode_token(token, expected_type=expected_type)


@router.post("/api/auth/login", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("15/minute")
def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None:
        # Equalize timing so unknown emails are indistinguishable (CWE-208).
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    now = datetime.now(timezone.utc)
    locked_until = user.locked_until
    if locked_until is not None:
        # SQLite may return naive datetimes; normalize to aware UTC.
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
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
    result, _refresh_jti = _issue_tokens(db, user, response, include_bearer=_want_bearer(request))
    log_audit(db, user.id, "USER_LOGIN", "user", user.id, f"User {user.email} logged in.")
    db.commit()
    return result


@router.post("/api/auth/refresh", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("30/minute")
def refresh_session(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> TokenResponse:
    presented = (
        (payload.refresh_token if payload else None)
        or request.cookies.get(REFRESH_COOKIE)
        or _bearer_token(request)
    )
    claims = _pop_token_claims(presented, "refresh")
    if claims is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    jti = claims.get("jti")
    if not isinstance(jti, str) or not jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    stored = db.query(RefreshToken).filter(RefreshToken.jti == jti).first()
    now = datetime.now(timezone.utc)
    if stored is None or stored.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or rotated")
    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")
    user = db.query(User).filter(User.id == stored.user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    # Rotate: revoke the presented refresh token, then issue a fresh pair.
    result, new_jti = _issue_tokens(db, user, response, include_bearer=_want_bearer(request))
    stored.revoked_at = now
    stored.replaced_by_jti = new_jti
    log_audit(db, user.id, "TOKEN_REFRESH", "user", user.id, f"User {user.email} refreshed session.")
    db.commit()
    return result


@router.post("/api/auth/logout", response_model=LogoutResponse)
@limiter.limit("30/minute")
def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    access_presented = request.cookies.get(ACCESS_COOKIE) or _bearer_token(request)
    refresh_presented = (
        (payload.refresh_token if payload else None)
        or request.cookies.get(REFRESH_COOKIE)
        or (None if access_presented and _bearer_token(request) else None)
    )
    # A Bearer token at logout is treated as the access token; a refresh
    # token presented as Bearer is also honoured via its type check below.
    now = datetime.now(timezone.utc)
    user_id: Optional[int] = None

    access_claims = _pop_token_claims(access_presented, "access")
    if access_claims is not None:
        ajti = access_claims.get("jti")
        sub = access_claims.get("sub")
        try:
            user_id = int(str(sub)) if sub is not None else None
        except (TypeError, ValueError):
            user_id = None
        if isinstance(ajti, str) and ajti and user_id is not None:
            exp = access_claims.get("exp")
            expires_at = datetime.fromtimestamp(exp, tz=timezone.utc) if isinstance(exp, (int, float)) else None
            existing = db.query(RevokedToken).filter(RevokedToken.jti == ajti).first()
            if existing is None:
                db.add(RevokedToken(jti=ajti, user_id=user_id, expires_at=expires_at, revoked_at=now))

    refresh_claims = _pop_token_claims(refresh_presented, "refresh")
    if refresh_claims is None and _bearer_token(request):
        # Bearer may carry the refresh token (CLI clients).
        refresh_claims = _pop_token_claims(_bearer_token(request), "refresh")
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

    _clear_auth_cookies(response)
    db.commit()
    return LogoutResponse(detail="Logged out")


@router.post("/api/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> User:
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


@router.get("/api/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/api/auth/session", response_model=SessionInfo)
@limiter.limit("60/minute")
def get_session(request: Request, user: User | None = Depends(get_current_user_optional)) -> SessionInfo:
    """Session probe for the SPA: always HTTP 200 (never a noisy 401 on
    /login), derives identity solely from the httpOnly cookie server-side.
    ``demo_enabled`` gates the demo sandbox quick-entry buttons."""
    settings = get_settings()
    if user is None:
        return SessionInfo(authenticated=False, user=None, demo_enabled=settings.allow_demo_seed)
    return SessionInfo(
        authenticated=True,
        user=UserOut.model_validate(user),
        demo_enabled=settings.allow_demo_seed,
    )


_DEMO_LOGIN_EMAILS = {
    "network_admin": "network@zeroout.ai",
    "system_admin": "sysadmin@zeroout.ai",
    "facility_manager": "manager.a@zeroout.ai",
    "procurement_officer": "procurement@zeroout.ai",
}


@router.post("/api/auth/demo-login", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("15/minute")
def demo_login(
    request: Request,
    payload: DemoLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Server-gated demo sandbox sign-in: issues the standard httpOnly
    cookie pair for a seeded demo role with no password ever reaching the
    browser. Enabled only when ALLOW_DEMO_SEED is true; otherwise 404."""
    settings = get_settings()
    if not settings.allow_demo_seed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    email = _DEMO_LOGIN_EMAILS[payload.role]
    user = db.query(User).filter(User.email == email).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    result, _refresh_jti = _issue_tokens(db, user, response, include_bearer=_want_bearer(request))
    log_audit(db, user.id, "DEMO_LOGIN", "user", user.id, f"Demo sandbox sign-in as {user.email}.")
    db.commit()
    return result


@router.post("/api/auth/change-password", response_model=UserOut)
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    """Change own password (also the forced-change gate exit): verifies the
    current password, clears must_change_password on success."""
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


@router.get("/api/users", response_model=List[UserOut])
def list_users(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> List[User]:
    return db.query(User).order_by(User.id.asc()).offset(offset).limit(limit).all()


@router.put("/api/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
) -> User:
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
