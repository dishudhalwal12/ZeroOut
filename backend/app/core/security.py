"""
Password hashing and JWT primitives.

Argon2id hashing (argon2-cffi) plus typed HS256 tokens carrying
type/jti/iat/exp claims; refresh tokens rotate and revoked jtis are
denylisted by the auth layer.
"""

import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

ph = PasswordHasher()
_settings = get_settings()
_storage_uri = _settings.effective_rate_limit_storage_uri
if _settings.is_production and _storage_uri == "memory://":
    logging.getLogger("zeroout.security").warning(
        "rate_limit_storage_memory_in_production storage_uri=memory:// "
        "Set REDIS_URL or RATE_LIMIT_STORAGE_URI (e.g. redis://...) for shared-store rate limiting across instances."
    )
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=_storage_uri,
)

# Precomputed Argon2id hash verified against on unknown-email logins so the
# response time does not reveal whether an account exists (CWE-208).
DUMMY_PASSWORD_HASH = ph.hash("zeroout-timing-equalization-dummy-password")


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id (argon2-cffi defaults)."""
    return ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Constant-work Argon2id verification; False on mismatch or malformed hashes."""
    try:
        return ph.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def new_jti() -> str:
    """Fresh random token identifier (uuid4 hex) for rotation/revocation tracking."""
    return uuid.uuid4().hex


def _encode_token(
    data: Mapping[str, object],
    expires_delta: timedelta,
    token_type: str,
) -> tuple[str, str, datetime]:
    """Sign a typed JWT payload (type/iat/exp/jti) with HS256 and SECRET_KEY."""
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + expires_delta
    jti = new_jti()
    to_encode: dict[str, object] = dict(data)
    to_encode.update({"exp": expire, "iat": now, "jti": jti, "type": token_type})
    token = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return token, jti, expire


def create_access_token(
    data: Mapping[str, object], expires_delta: timedelta | None = None
) -> tuple[str, str, datetime]:
    """Create a short-lived access token. Returns (token, jti, expires_at)."""
    settings = get_settings()
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return _encode_token(data, delta, "access")


def create_refresh_token(
    data: Mapping[str, object], expires_delta: timedelta | None = None
) -> tuple[str, str, datetime]:
    """Create a rotating refresh token. Returns (token, jti, expires_at)."""
    settings = get_settings()
    delta = expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    return _encode_token(data, delta, "refresh")


def decode_token(token: str, expected_type: str | None = None) -> dict[str, object] | None:
    """Verify signature/expiry and expected type; return claims or None (never raises)."""
    settings = get_settings()
    try:
        payload: dict[str, object] = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
    except jwt.PyJWTError:
        return None
    if expected_type is not None:
        # Every JWT must carry an explicit type and jti (no legacy typeless
        # fallback): wrong/missing type or missing jti fails closed.
        if payload.get("type") != expected_type:
            return None
        jti = payload.get("jti")
        if not isinstance(jti, str) or not jti:
            return None
    return payload


def decode_access_token(token: str) -> dict[str, object] | None:
    """Decode an access-type token; None for refresh/other/malformed tokens."""
    return decode_token(token, expected_type="access")
