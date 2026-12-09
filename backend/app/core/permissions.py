from typing import Callable, Iterable, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import get_db
from app.models import User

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

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception
    sub = payload.get("sub")
    if sub is None:
        raise credentials_exception
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def require_roles(allowed_roles: Iterable[str]) -> Callable[[User], User]:
    allowed_set = set(allowed_roles)

    def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation",
            )
        return current_user

    return _role_checker


def is_network_wide_role(user: User) -> bool:
    return user.role in {ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_PROCUREMENT_OFFICER}


def verify_facility_access(user: User, facility_id: Optional[int]) -> None:
    if is_network_wide_role(user):
        return
    if user.facility_id is None or facility_id != user.facility_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for the requested facility",
        )
