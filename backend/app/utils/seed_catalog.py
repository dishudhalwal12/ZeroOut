"""Static seed catalogs and scenario builders for the demo dataset.

Split from app.utils.seed (which keeps the seeding orchestration and the
production bootstrap policy): catalog data (facilities/suppliers/medicines),
demo-user/supplier factories, inventory scenario helper, consumption-history
generation (deterministic seed=42 dynamics), and orders/alerts seeding.
"""

import math
import os
import random
import secrets
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.permissions import (
    ROLE_FACILITY_MANAGER,
    ROLE_NETWORK_ADMIN,
    ROLE_PROCUREMENT_OFFICER,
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
    PurchaseOrder,
    Supplier,
    Transfer,
    User,
)


def demo_seed_password() -> str:
    """Password for seeded demo-sandbox users.

    From DEMO_SEED_PASSWORD when set (tests/local dev fixtures); otherwise
    a strong random password generated per boot, so no demo credential is
    ever published or hard-coded. Browser sign-in uses the server-gated
    POST /api/auth/demo-login instead of any password.
    """
    return os.getenv("DEMO_SEED_PASSWORD") or secrets.token_urlsafe(24)


# Last-mile demand dynamics for the consumption generator (deterministic):
# Mon..Sun clinic cadence, fixed-date holiday dips, and localized outbreak
# windows (facility ids are 1-based in creation order).
_WEEKDAY_FACTORS = (0.72, 1.18, 1.28, 1.15, 1.02, 0.62, 0.55)
_HOLIDAY_MD = {(1, 1), (1, 26), (8, 15), (10, 2), (12, 25)}
_OUTBREAK_WINDOWS = (
    (frozenset({3, 7, 11}), 120, 140, 1.6),
    (frozenset({5, 9}), 55, 72, 1.5),
)

FACILITIES_DATA: list[tuple[str, str, str, str, float, float, int]] = [
    ("Facility A - Apex Metro Medical Center", "FAC-A", "Tertiary Hospital", "Connaught Place, New Delhi", 28.6315, 77.2167, 5000),
    ("Facility B - Central Logistics Hub", "FAC-B", "Regional Depot", "Sector 18, Gurugram", 28.4950, 77.0880, 12000),
    ("Facility C - East Corridor Clinic", "FAC-C", "Community Clinic", "Sector 62, Noida", 28.6270, 77.3720, 2500),
    ("Facility D - Faridabad District Hospital", "FAC-D", "District Hospital", "NIT Faridabad, Faridabad", 28.4089, 77.3178, 4500),
    ("Facility E - Ghaziabad Trauma Center", "FAC-E", "Specialty Hospital", "Raj Nagar, Ghaziabad", 28.6692, 77.4501, 4000),
    ("Facility F - Jaipur Rural Health Center", "FAC-F", "Primary Health Center", "Sanganer, Jaipur", 26.9124, 75.7873, 2000),
    ("Facility G - Chandigarh Regional Hospital", "FAC-G", "Regional Hospital", "Sector 32, Chandigarh", 30.7333, 76.7672, 5500),
    ("Facility H - Dehradun District Clinic", "FAC-H", "District Clinic", "Rajpur Road, Dehradun", 30.3165, 78.0322, 3000),
    ("Facility I - Agra Community Hospital", "FAC-I", "Community Hospital", "MG Road, Agra", 27.1767, 78.0081, 2800),
    ("Facility J - Alwar Maternal Care", "FAC-J", "Maternal Hospital", "Delhi Road, Alwar", 27.5530, 76.6349, 2200),
    ("Facility K - Rohtak Primary Health Center", "FAC-K", "Primary Health Center", "Delhi Road, Rohtak", 28.8942, 76.5840, 1800),
    ("Facility L - Meerut MedDepot", "FAC-L", "Regional Depot", "Garh Road, Meerut", 28.9845, 77.7069, 9500),
]

# (name, contact, lead days, price factor, reliability 0-100, MOQ)
SUPPLIERS_DATA: list[tuple[str, str, int, float, int, int]] = [
    ("MedCore National Supply", "supply@medcoresupply.sim | +91-80-4001-1100", 5, 1.05, 88, 50),
    ("Vanguard Pharma Logistics", "orders@vanguardpharma.sim | +91-80-4002-2200", 7, 0.95, 82, 100),
    ("CryoLine Cold-Chain", "coldchain@cryoline.sim | +91-80-4003-3300", 4, 1.25, 90, 25),
    ("Surya Essential Generics", "desk@suryaessential.sim | +91-80-4004-4400", 10, 0.85, 75, 200),
    ("PrimeCare Clinical Depots", "dispatch@primecaredepots.sim | +91-80-4005-5500", 6, 1.0, 85, 75),
    ("RapidMed Emergency Supply", "urgent@rapidmedsupply.sim | +91-80-4006-6600", 3, 1.35, 70, 10),
]

MEDICINES_DATA: list[tuple[str, str, str, str, str, str, int, float, str]] = [
    ("Medicine X (Ceftriaxone 1g Inj)", "Ceftriaxone Sodium", "MED-X", "Antibiotics", "vial", "Critical", 10, 85.0, "Room Temperature (15-25C)"),
    ("Medicine Y (Norepinephrine 4mg)", "Norepinephrine Bitartrate", "MED-Y", "Emergency", "ampoule", "Critical", 15, 220.0, "Cold Chain (2-8C)"),
    ("Insulin Glargine 100U/ml", "Insulin Glargine", "MED-003", "Diabetes", "pen", "Critical", 30, 450.0, "Cold Chain (2-8C)"),
    ("Amoxicillin 500mg", "Amoxicillin Trihydrate", "MED-004", "Antibiotics", "strip", "Essential", 80, 45.0, "Room Temperature (15-25C)"),
    ("Paracetamol 650mg", "Acetaminophen", "MED-005", "Analgesics", "strip", "Standard", 120, 18.0, "Room Temperature (15-25C)"),
    ("Atorvastatin 20mg", "Atorvastatin Calcium", "MED-006", "Cardiovascular", "strip", "Essential", 60, 55.0, "Room Temperature (15-25C)"),
    ("Salbutamol Inhaler 100mcg", "Albuterol Sulfate", "MED-007", "Respiratory", "inhaler", "Critical", 25, 160.0, "Room Temperature (15-25C)"),
    ("Ringer Lactate 500ml", "Compound Sodium Lactate", "MED-008", "IV Fluids", "bottle", "Critical", 60, 42.0, "Room Temperature (15-25C)"),
    ("Normal Saline 0.9% 500ml", "Sodium Chloride", "MED-009", "IV Fluids", "bottle", "Critical", 80, 35.0, "Room Temperature (15-25C)"),
    ("Epinephrine 1mg/ml", "Adrenaline", "MED-010", "Emergency", "ampoule", "Critical", 20, 95.0, "Protected from Light (15-25C)"),
    ("Azithromycin 500mg", "Azithromycin", "MED-011", "Antibiotics", "strip", "Essential", 50, 75.0, "Room Temperature (15-25C)"),
    ("Metformin 500mg", "Metformin Hydrochloride", "MED-012", "Diabetes", "strip", "Essential", 100, 22.0, "Room Temperature (15-25C)"),
    ("Amlodipine 5mg", "Amlodipine Besylate", "MED-013", "Cardiovascular", "strip", "Essential", 70, 28.0, "Room Temperature (15-25C)"),
    ("Omeprazole 20mg", "Omeprazole", "MED-014", "Gastrointestinal", "strip", "Standard", 80, 30.0, "Room Temperature (15-25C)"),
    ("Enoxaparin 40mg Inj", "Enoxaparin Sodium", "MED-015", "Cardiovascular", "syringe", "Critical", 20, 380.0, "Room Temperature (15-25C)"),
    ("Heparin 5000IU/ml", "Heparin Sodium", "MED-016", "Cardiovascular", "vial", "Critical", 25, 190.0, "Room Temperature (15-25C)"),
    ("Oxytocin 10IU/ml", "Oxytocin", "MED-017", "Maternal Health", "ampoule", "Critical", 30, 48.0, "Cold Chain (2-8C)"),
    ("Magnesium Sulfate 50%", "Magnesium Sulfate", "MED-018", "Maternal Health", "ampoule", "Critical", 25, 32.0, "Room Temperature (15-25C)"),
    ("Budesonide Nebulizer 0.5mg", "Budesonide", "MED-019", "Respiratory", "respule", "Essential", 40, 65.0, "Room Temperature (15-25C)"),
    ("Dexamethasone 4mg/ml", "Dexamethasone Sodium", "MED-020", "Emergency", "vial", "Critical", 35, 38.0, "Room Temperature (15-25C)"),
    ("Ondansetron 4mg/2ml", "Ondansetron", "MED-021", "Gastrointestinal", "ampoule", "Standard", 45, 25.0, "Room Temperature (15-25C)"),
    ("Furosemide 20mg/2ml", "Furosemide", "MED-022", "Cardiovascular", "ampoule", "Essential", 40, 24.0, "Room Temperature (15-25C)"),
    ("Ciprofloxacin 500mg", "Ciprofloxacin", "MED-023", "Antibiotics", "strip", "Essential", 55, 48.0, "Room Temperature (15-25C)"),
    ("Meropenem 1g Inj", "Meropenem", "MED-024", "Antibiotics", "vial", "Critical", 15, 620.0, "Room Temperature (15-25C)"),
    ("Tetanus Toxoid Vaccine", "Tetanus Vaccine", "MED-025", "Vaccines", "vial", "Critical", 30, 55.0, "Cold Chain (2-8C)"),
    ("Rabies Vaccine (Purified)", "Rabies Antigens", "MED-026", "Vaccines", "vial", "Critical", 20, 340.0, "Cold Chain (2-8C)"),
    ("Atropine Sulfate 0.6mg", "Atropine", "MED-027", "Emergency", "ampoule", "Critical", 20, 28.0, "Room Temperature (15-25C)"),
    ("Midazolam 5mg/5ml", "Midazolam", "MED-028", "Emergency", "ampoule", "Essential", 20, 90.0, "Protected from Light (15-25C)"),
    ("Pantoprazole 40mg IV", "Pantoprazole Sodium", "MED-029", "Gastrointestinal", "vial", "Essential", 45, 52.0, "Room Temperature (15-25C)"),
    ("ORS Sachet 20.5g", "Oral Rehydration Salts", "MED-030", "IV Fluids", "sachet", "Standard", 150, 12.0, "Room Temperature (15-25C)"),
    ("Doxycycline 100mg", "Doxycycline Hyclate", "MED-031", "Antibiotics", "strip", "Essential", 60, 34.0, "Room Temperature (15-25C)"),
    ("Losartan 50mg", "Losartan Potassium", "MED-032", "Cardiovascular", "strip", "Essential", 70, 36.0, "Room Temperature (15-25C)"),
]

def create_demo_users(db: Session, facilities: list[Facility]) -> list[User]:
    # 2. Users (4 RBAC roles) — demo sandbox only.
    # Local Development / Demo Seed Only (disabled in production): these
    # demo accounts are created only by seed_database(), which the app
    # lifespan never invokes in production unless ALLOW_DEMO_SEED=true.
    # Their shared password comes from demo_seed_password() (env or random
    # per boot) and is never exposed to the browser; sandbox roles are
    # seeded with must_change_password=False so judges can explore freely,
    # while real accounts (API-created, bootstrap admin) must change theirs.
    demo_password = demo_seed_password()
    users_data = [
        ("System Operations Lead", "sysadmin@zeroout.ai", ROLE_SYSTEM_ADMIN, None),
        ("Network Command Lead", "network@zeroout.ai", ROLE_NETWORK_ADMIN, None),
        ("Facility A Operations", "manager.a@zeroout.ai", ROLE_FACILITY_MANAGER, facilities[0].id),
        ("Supply Procurement Lead", "procurement@zeroout.ai", ROLE_PROCUREMENT_OFFICER, None),
    ]
    users: list[User] = []
    for full_name, email, role, fac_id in users_data:
        u = User(
            full_name=full_name,
            email=email,
            password_hash=hash_password(demo_password),
            role=role,
            facility_id=fac_id,
            is_active=True,
            must_change_password=False,
        )
        db.add(u)
        users.append(u)
    db.flush()
    return users

def create_suppliers(db: Session) -> list[Supplier]:
    suppliers: list[Supplier] = []
    for sname, contact, lead, price_factor, reliability, moq in SUPPLIERS_DATA:
        s = Supplier(
            supplier_name=sname,
            contact_information=contact,
            average_lead_time_days=lead,
            price_factor=price_factor,
            reliability_score=reliability,
            min_order_quantity=moq,
            is_active=True,
        )
        db.add(s)
        suppliers.append(s)
    db.flush()
    return suppliers

def add_inventory_with_batches(
    db: Session,
    inventories_map: dict[tuple[int, int], Inventory],
    fac: Facility,
    med: Medicine,
    batch_specs: list[tuple[str, int, int, int]],
    today: date,
    reserved: int = 0,
) -> Inventory:
    total_qty = sum(b[1] for b in batch_specs)
    inv = Inventory(
        facility_id=fac.id,
        medicine_id=med.id,
        total_quantity=total_qty,
        reserved_quantity=reserved,
    )
    db.add(inv)
    db.flush()
    inventories_map[(fac.id, med.id)] = inv

    for suffix, qty, mfg_ago, exp_in in batch_specs:
        batch = MedicineBatch(
            inventory_id=inv.id,
            batch_number=f"{med.medicine_code}-{fac.facility_code}-{suffix}",
            quantity=qty,
            manufacturing_date=today - timedelta(days=mfg_ago),
            expiry_date=today + timedelta(days=exp_in),
            storage_requirements=med.storage_requirements,
        )
        db.add(batch)
    return inv

def build_consumption_rows(
    inventories_map: dict[tuple[int, int], Inventory],
    facilities: list[Facility],
    medicines: list[Medicine],
    med_x: Medicine,
    med_y: Medicine,
    today: date,
    rng: random.Random,
) -> list[ConsumptionHistory]:
    # 6. Consumption History (180 days for core facility-medicine pairs, deterministic)
    consumption_rows: list[ConsumptionHistory] = []
    days_history = 180
    for (fac_id, med_id), inv in inventories_map.items():
        # Determine base daily demand
        if med_id == med_x.id and fac_id == facilities[0].id:
            base_demand = 2.0
        elif med_id == med_x.id and fac_id == facilities[1].id:
            base_demand = 5.0
        elif med_id == med_x.id and fac_id == facilities[2].id:
            base_demand = 3.0
        elif med_id == med_y.id and fac_id == facilities[0].id:
            base_demand = 3.0
        else:
            # Generate realistic daily demand relative to safety stock (1 to 18 units/day)
            med_obj = next(m for m in medicines if m.id == med_id)
            base_demand = max(1.5, round(med_obj.minimum_safety_stock / rng.uniform(4.0, 8.0), 1))

        # For primary demo facilities (A, B, C, D, E) and first 12 medicines, generate full 180-day series
        # For others, generate 45-day series to keep seed fast & compact
        num_days = days_history if (fac_id <= facilities[4].id and med_id <= medicines[11].id) else 45

        # Forward stock simulation for censoring: dispensed units are capped
        # by on-hand stock (replenished to current inventory level after a
        # zero-stock day), so capped days are flagged stockout_censored.
        stock_sim = inv.total_quantity
        for d_offset in range(num_days, 0, -1):
            c_date = today - timedelta(days=d_offset)
            censored = False
            # Keep exact deterministic mean for MED-X and MED-Y demo pairs
            if med_id in (med_x.id, med_y.id) and fac_id in (facilities[0].id, facilities[1].id, facilities[2].id):
                qty = int(round(base_demand))
            else:
                progress = (num_days - d_offset) / max(1, num_days)
                trend_slope = (((med_id * 3 + fac_id * 7) % 5) - 2) * 0.18
                trend_factor = 1.0 + trend_slope * progress
                weekday_factor = _WEEKDAY_FACTORS[c_date.weekday()]
                doy = c_date.timetuple().tm_yday
                seasonal_factor = (
                    1.0
                    + 0.22 * math.sin(2 * math.pi * doy / 365.0 + (med_id % 24) * (2 * math.pi / 24))
                    + 0.12 * math.sin(2 * math.pi * doy / 30.44 + fac_id)
                )
                # Periodic outbreak wave (~31d cycle, pair-specific phase):
                # learnable from lag/rolling momentum, realistic resurgences.
                wave_phase = ((med_id * 5 + fac_id * 11) % 31)
                wave = max(0.0, math.sin(2 * math.pi * ((num_days - d_offset + wave_phase) % 31) / 31.0))
                outbreak_factor = 1.0 + 0.35 * wave
                if med_obj.category in ("Respiratory", "Antibiotics") and c_date.month in (7, 8, 9):
                    outbreak_factor *= 1.35  # monsoon respiratory surge
                for fac_ids, lo, hi, factor in _OUTBREAK_WINDOWS:
                    if fac_id in fac_ids and lo <= d_offset <= hi:
                        outbreak_factor *= factor
                holiday_factor = 0.62 if (c_date.month, c_date.day) in _HOLIDAY_MD else 1.0
                noise = rng.uniform(0.86, 1.14)
                planned = max(
                    0,
                    int(
                        round(
                            base_demand
                            * trend_factor
                            * weekday_factor
                            * seasonal_factor
                            * outbreak_factor
                            * holiday_factor
                            * noise
                        )
                    ),
                )
                if stock_sim <= 0:
                    stock_sim += inv.total_quantity  # resupply arrived since yesterday
                if planned <= stock_sim:
                    qty = planned
                    stock_sim -= planned
                else:
                    qty = stock_sim
                    censored = True
                    stock_sim = 0

            consumption_rows.append(
                ConsumptionHistory(
                    facility_id=fac_id,
                    medicine_id=med_id,
                    consumption_date=c_date,
                    quantity_consumed=qty,
                    stockout_censored=censored,
                )
            )
    return consumption_rows

def seed_orders_alerts(
    db: Session,
    facilities: list[Facility],
    medicines: list[Medicine],
    inventories_map: dict[tuple[int, int], Inventory],
    suppliers: list[Supplier],
    users: list[User],
    today: date,
    med_x: Medicine,
    med_y: Medicine,
) -> None:
    # 7. Confirmed Incoming Purchase Orders (so procurement & stockout calculations account for them)
    po1 = PurchaseOrder(
        facility_id=facilities[3].id,
        supplier_id=suppliers[0].id,
        medicine_id=medicines[3].id,
        quantity=120,
        order_date=today - timedelta(days=2),
        expected_delivery_date=today + timedelta(days=3),
        status="confirmed",
        approved_by=users[3].id,
    )
    po2 = PurchaseOrder(
        facility_id=facilities[4].id,
        supplier_id=suppliers[2].id,
        medicine_id=medicines[2].id,
        quantity=60,
        order_date=today - timedelta(days=1),
        expected_delivery_date=today + timedelta(days=3),
        status="confirmed",
        approved_by=users[3].id,
    )
    db.add_all([po1, po2])

    # 8. Sample Transfer (pending approval)
    med_x_b_batch = (
        db.query(MedicineBatch)
        .filter(MedicineBatch.inventory_id == inventories_map[(facilities[1].id, med_x.id)].id)
        .order_by(MedicineBatch.expiry_date.asc())
        .first()
    )
    if med_x_b_batch:
        sample_transfer = Transfer(
            source_facility_id=facilities[1].id,
            destination_facility_id=facilities[0].id,
            medicine_id=med_x.id,
            batch_id=med_x_b_batch.id,
            quantity=25,
            transportation_time_days=0.5,
            status="proposed",
            proposed_by=users[1].id,
        )
        db.add(sample_transfer)

    # 9. Initial Alerts & Audit Log
    db.add(
        Alert(
            facility_id=facilities[0].id,
            medicine_id=med_x.id,
            alert_type="stockout_risk",
            severity="critical",
            title="Critical Stockout Risk: Medicine X at Facility A",
            message="Facility A has 5 units of Medicine X (2.5 days of stock remaining). Redistribution from Facility B is recommended.",
            is_resolved=False,
        )
    )
    db.add(
        Alert(
            facility_id=facilities[0].id,
            medicine_id=med_y.id,
            alert_type="stockout_risk",
            severity="critical",
            title="Critical Shortage (No Donor): Medicine Y at Facility A",
            message="Facility A has 4 units of Medicine Y (1.3 days of stock). No network facility has transferable surplus; procurement required.",
            is_resolved=False,
        )
    )
    db.add(
        AuditLog(
            user_id=users[0].id,
            action="SYSTEM_SEED",
            entity_type="system",
            entity_id=None,
            description="Initialized ZeroOut simulated healthcare supply-chain dataset (seed=42).",
        )
    )


def populate_remaining_inventory(
    db: Session,
    inventories_map: dict[tuple[int, int], Inventory],
    facilities: list[Facility],
    medicines: list[Medicine],
    med_y: Medicine,
    today: date,
    rng: random.Random,
) -> None:
    # Populate remaining inventory & batches across all 12 facilities & 32 medicines
    # Ensure 150+ batches total including expired, critical expiry, approaching expiry, and safe batches
    for f_idx, fac in enumerate(facilities):
        for m_idx, med in enumerate(medicines):
            if (fac.id, med.id) in inventories_map:
                continue
            # Skip some non-critical medicines at small PHCs for realism
            if f_idx >= 8 and m_idx >= 18 and rng.random() < 0.45:
                continue

            # Create varied stock profiles: low stock, normal, surplus, near-expiry
            profile = (f_idx * 7 + m_idx * 3) % 10
            if med.id == med_y.id:
                # Keep all other facilities low on MED-Y so Scenario 2 has no safe donor
                qty1 = max(2, med.minimum_safety_stock - rng.randint(2, 8))
                add_inventory_with_batches(db, inventories_map, fac, med, [("B01", qty1, 100, 150)], today)
            elif profile in (0, 1):  # Low / shortage risk
                qty1 = max(3, int(med.minimum_safety_stock * rng.uniform(0.2, 0.6)))
                add_inventory_with_batches(db, inventories_map, fac, med, [("B01", qty1, 110, rng.randint(60, 180))], today)
            elif profile in (2, 3):  # Surplus at depots/large hospitals
                qty1 = int(med.minimum_safety_stock * rng.uniform(2.5, 4.5))
                qty2 = int(med.minimum_safety_stock * rng.uniform(1.5, 2.5))
                exp1 = rng.randint(22, 42) if profile == 2 else rng.randint(120, 260)
                add_inventory_with_batches(db, inventories_map,
                    fac,
                    med,
                    [("B01", qty1, 180, exp1), ("B02", qty2, 45, rng.randint(200, 360))], today)
            elif profile == 4:  # Includes an expired or critical-expiry batch
                exp_days = -5 if (f_idx + m_idx) % 2 == 0 else rng.randint(5, 14)
                qty_exp = rng.randint(8, 25)
                qty_safe = int(med.minimum_safety_stock * rng.uniform(1.2, 2.0))
                add_inventory_with_batches(db, inventories_map,
                    fac,
                    med,
                    [("EXP", qty_exp, 300, exp_days), ("B02", qty_safe, 60, rng.randint(140, 280))], today)
            else:  # Healthy balanced stock
                qty1 = int(med.minimum_safety_stock * rng.uniform(1.3, 2.4))
                add_inventory_with_batches(db, inventories_map, fac, med, [("B01", qty1, 90, rng.randint(90, 300))], today)

