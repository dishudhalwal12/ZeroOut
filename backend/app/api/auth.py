from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.permissions import (
    ALL_ROLES,
    ROLE_SYSTEM_ADMIN,
    get_current_user,
    require_roles,
)
from app.core.security import DUMMY_PASSWORD_HASH, create_access_token, hash_password, limiter, verify_password
from app.database.session import get_db
from app.models import Facility, User
from app.schemas import LoginRequest, TokenResponse, UserCreate, UserOut, UserUpdate
from app.utils.audit import log_audit

router = APIRouter(tags=["Authentication & Users"])


@router.post("/api/auth/login", response_model=TokenResponse)
@limiter.limit("15/minute")
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None:
        # Equalize timing so unknown emails are indistinguishable (CWE-208).
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )
    token = create_access_token({"sub": str(user.id), "role": user.role})
    log_audit(db, user.id, "USER_LOGIN", "user", user.id, f"User {user.email} logged in.")
    db.commit()
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/api/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
):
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
    )
    db.add(user)
    db.flush()
    log_audit(db, current_user.id, "USER_CREATED", "user", user.id, f"Created user {user.email} ({user.role}).")
    db.commit()
    db.refresh(user)
    return user


@router.get("/api/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/api/users", response_model=List[UserOut])
def list_users(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
):
    return db.query(User).order_by(User.id.asc()).offset(offset).limit(limit).all()


@router.put("/api/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([ROLE_SYSTEM_ADMIN])),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.role is not None and payload.role not in ALL_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if payload.facility_id is not None and not db.query(Facility).filter(Facility.id == payload.facility_id).first():
        raise HTTPException(status_code=422, detail="Referenced facility does not exist")

    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, val)
    log_audit(db, current_user.id, "USER_UPDATED", "user", user.id, f"Updated user {user.email}.")
    db.commit()
    db.refresh(user)
    return user
