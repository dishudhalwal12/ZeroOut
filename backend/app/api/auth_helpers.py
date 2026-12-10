"""Cohesive auth helpers extracted from app/api/auth.py (cookie/token plumbing)."""


from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, create_refresh_token, decode_token
from app.models import RefreshToken, User
from app.schemas import TokenResponse, UserOut

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"

LOCKOUT_THRESHOLD = 5


def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        ACCESS_COOKIE, access_token, httponly=True, samesite="lax",
        secure=settings.cookie_secure, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE, refresh_token, httponly=True, samesite="lax",
        secure=settings.cookie_secure, max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60, path="/api/auth",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(ACCESS_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth", secure=settings.cookie_secure, httponly=True, samesite="lax")


def want_bearer(request: Request) -> bool:
    return request.headers.get("X-Token-Response", "").strip().lower() == "bearer"


def issue_tokens(db: Session, user: User, response: Response, include_bearer: bool = False) -> tuple[TokenResponse, str]:
    access_token, _j, _e = create_access_token({"sub": str(user.id), "role": user.role})
    refresh_token, refresh_jti, refresh_exp = create_refresh_token({"sub": str(user.id), "role": user.role})
    db.add(RefreshToken(user_id=user.id, jti=refresh_jti, expires_at=refresh_exp, revoked_at=None))
    db.flush()
    set_auth_cookies(response, access_token, refresh_token)
    if include_bearer:
        return TokenResponse(access_token=access_token, token_type="bearer", refresh_token=refresh_token, user=UserOut.model_validate(user)), refresh_jti
    return TokenResponse(user=UserOut.model_validate(user)), refresh_jti


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else None


def pop_token_claims(token: str | None, expected_type: str) -> dict[str, object] | None:
    return decode_token(token, expected_type=expected_type) if token else None
