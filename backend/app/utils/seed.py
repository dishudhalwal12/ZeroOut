"""
Database seeding orchestration and production bootstrap policy.

Demo seeding runs only outside production or with
ALLOW_DEMO_SEED=true; in production the first admin is bootstrapped
from ADMIN_EMAIL/ADMIN_PASSWORD. Catalog data and builders live in
seed_catalog/seed_consumption.
"""

import random
from datetime import date

from sqlalchemy.orm import Session

from app.core.permissions import (
    ROLE_SYSTEM_ADMIN,
)
from app.core.security import hash_password
from app.models import (
    Alert,
    AuditLog,
    ConsumptionHistory,
    Facility,
    Inventory,
    Medicine,
    MedicineBatch,
    Prediction,
    PurchaseOrder,
    Recommendation,
    RefreshToken,
    RevokedToken,
    Supplier,
    Transfer,
    User,
)
from app.utils.seed_catalog import (
    FACILITIES_DATA,
    MEDICINES_DATA,
    add_inventory_with_batches,
    create_demo_users,
    create_suppliers,
    populate_remaining_inventory,
    seed_orders_alerts,
)
from app.utils.seed_consumption import build_consumption_rows

_DEMO_USER_EMAILS = ["sysadmin@zeroout.ai", "network@zeroout.ai", "manager.a@zeroout.ai", "procurement@zeroout.ai"]


def _reconcile_existing_seed(db: Session) -> dict[str, int | str] | None:
    """Idempotent sandbox reconciliation when facilities already exist.

    Demo users seeded by older builds may carry must_change_password=True;
    sandbox roles must stay freely explorable via server-gated demo-login.
    Real accounts (API-created/bootstrap) are not demo emails and are
    never touched by this. Returns the early-exit payload, else None.
    """
    if db.query(Facility).count() == 0:
        return None
    db.query(User).filter(
        User.email.in_(_DEMO_USER_EMAILS),
        User.must_change_password.is_(True),
    ).update({"must_change_password": False}, synchronize_session=False)
    db.commit()
    return {"status": 0, "facilities": db.query(Facility).count()}


def _wipe_all_tables(db: Session) -> None:
    """Delete every seeded table (no commit: caller owns the atomic transaction)."""
    for model in [
        RefreshToken,
        RevokedToken,
        AuditLog,
        Alert,
        Recommendation,
        Prediction,
        Transfer,
        PurchaseOrder,
        ConsumptionHistory,
        MedicineBatch,
        Inventory,
        Supplier,
        Medicine,
        User,
        Facility,
    ]:
        db.query(model).delete()
    # No commit here: force_reset is one atomic transaction (single
    # commit at the end of seed_database); callers roll back on error.
    db.flush()


def _create_facilities(db: Session) -> list[Facility]:
    """Insert the 12 catalog facilities (deterministic order) and flush."""
    facilities: list[Facility] = []
    for name, code, ftype, addr, lat, lon, cap in FACILITIES_DATA:
        fac = Facility(
            facility_name=name,
            facility_code=code,
            facility_type=ftype,
            address=addr,
            latitude=lat,
            longitude=lon,
            minimum_storage_capacity=cap,
            is_active=True,
        )
        db.add(fac)
        facilities.append(fac)
    db.flush()
    return facilities


def _create_medicines(db: Session) -> list[Medicine]:
    """Insert the 32 catalog medicines (MED-X first, MED-Y second) and flush."""
    medicines: list[Medicine] = []
    for mname, gname, mcode, cat, unit, crit, safety, price, storage in MEDICINES_DATA:
        med = Medicine(
            medicine_name=mname,
            generic_name=gname,
            medicine_code=mcode,
            category=cat,
            unit=unit,
            criticality=crit,
            minimum_safety_stock=safety,
            unit_price=price,
            storage_requirements=storage,
            is_active=True,
        )
        db.add(med)
        medicines.append(med)
    db.flush()
    return medicines


def _seed_demo_scenarios(
    db: Session,
    facilities: list[Facility],
    medicines: list[Medicine],
    today: date,
    rng: random.Random,
) -> dict[tuple[int, int], Inventory]:
    """Medicine X/Y demo scenarios plus remaining inventory, then flush."""
    med_x = medicines[0]
    med_y = medicines[1]
    inventories_map: dict[tuple[int, int], Inventory] = {}
    # Scenario 1: Medicine X (Redistribution Demo)
    # Facility A: 5 units, avg consumption 2/day
    add_inventory_with_batches(db, inventories_map, facilities[0], med_x, [("B01", 5, 90, 180)], today)
    # Facility B: 100 units, avg consumption 5/day, safety stock 10 -> large transferable surplus!
    add_inventory_with_batches(
        db, inventories_map, facilities[1], med_x, [("B01", 40, 120, 40), ("B02", 60, 60, 210)], today
    )
    # Facility C: 20 units, avg consumption 3/day
    add_inventory_with_batches(db, inventories_map, facilities[2], med_x, [("B01", 20, 100, 150)], today)
    # Scenario 2: Medicine Y (No Donor Surplus -> Procurement Demo)
    # Facility A: 4 units, avg consumption 3/day (Critical)
    add_inventory_with_batches(db, inventories_map, facilities[0], med_y, [("B01", 4, 80, 120)], today)
    # Facility B: 16 units (safety stock 15 -> only 1 unit above safety, not enough to help)
    add_inventory_with_batches(db, inventories_map, facilities[1], med_y, [("B01", 16, 90, 160)], today)
    # Facility C: 10 units (below safety stock 15)
    add_inventory_with_batches(db, inventories_map, facilities[2], med_y, [("B01", 10, 70, 140)], today)
    populate_remaining_inventory(db, inventories_map, facilities, medicines, med_y, today, rng)
    db.flush()
    return inventories_map


def seed_database(db: Session, force_reset: bool = False) -> dict[str, "int | str"]:
    """
    Deterministically seed realistic simulated healthcare supply-chain data.
    Uses a fixed random seed (42) for reproducible demonstration data.
    """
    if not force_reset:
        reconciled = _reconcile_existing_seed(db)
        if reconciled is not None:
            return reconciled
    if force_reset:
        _wipe_all_tables(db)

    rng = random.Random(42)
    today = date.today()
    facilities = _create_facilities(db)
    users = create_demo_users(db, facilities)
    db.flush()
    suppliers = create_suppliers(db)
    medicines = _create_medicines(db)
    inventories_map = _seed_demo_scenarios(db, facilities, medicines, today, rng)
    consumption_rows = build_consumption_rows(
        inventories_map, facilities, medicines, medicines[0], medicines[1], today, rng
    )
    db.bulk_save_objects(consumption_rows)
    db.flush()
    seed_orders_alerts(db, facilities, medicines, inventories_map, suppliers, users, today, medicines[0], medicines[1])
    db.commit()
    return {
        "facilities": len(facilities),
        "medicines": len(medicines),
        "inventories": len(inventories_map),
        "consumption_records": len(consumption_rows),
        "suppliers": len(suppliers),
        "users": len(users),
    }


def should_seed_demo(environment: str, allow_demo_seed: bool) -> bool:
    """Demo seeding runs outside production, or only when explicitly opted in."""
    return environment != "production" or allow_demo_seed


def bootstrap_admin(db: Session, admin_email: str, admin_password: str) -> User:
    """Create the single initial production admin from environment variables.

    Raises RuntimeError (fail startup cleanly) when the env credentials are
    missing or the password is shorter than 12 characters. Never creates any
    default/demo account.
    """
    email = (admin_email or "").strip()
    if not email or "@" not in email:
        raise RuntimeError(
            "Refusing to start in production with no users and no valid ADMIN_EMAIL; "
            "set ADMIN_EMAIL and ADMIN_PASSWORD (min 12 chars) to bootstrap the initial admin."
        )
    if len(admin_password or "") < 12:
        raise RuntimeError(
            "Refusing to start in production with no users and a missing/short ADMIN_PASSWORD; "
            "set ADMIN_PASSWORD to at least 12 characters."
        )
    admin = User(
        full_name="ZeroOut System Administrator",
        email=email,
        password_hash=hash_password(admin_password),
        role=ROLE_SYSTEM_ADMIN,
        facility_id=None,
        is_active=True,
        must_change_password=True,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def initialize_database(
    db: Session,
    environment: str,
    allow_demo_seed: bool,
    admin_email: str = "",
    admin_password: str = "",
) -> dict[str, int | str]:
    """Startup data policy: demo-seed only outside production (or when
    ALLOW_DEMO_SEED=true); in production bootstrap the env admin instead and
    never create default demo accounts."""
    if should_seed_demo(environment, allow_demo_seed):
        result = seed_database(db, force_reset=False)
        return {k: v for k, v in result.items()}
    if db.query(User).count() == 0:
        admin = bootstrap_admin(db, admin_email, admin_password)
        return {"status": "admin_bootstrapped", "users": 1, "admin_email": admin.email}
    return {"status": "existing_users", "users": db.query(User).count()}
