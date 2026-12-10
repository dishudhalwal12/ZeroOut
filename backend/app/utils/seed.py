from datetime import date, timedelta
import random
from typing import Dict, List, Tuple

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
    Prediction,
    PurchaseOrder,
    Recommendation,
    RefreshToken,
    RevokedToken,
    Supplier,
    Transfer,
    User,
)


def seed_database(db: Session, force_reset: bool = False) -> Dict[str, "int | str"]:
    """
    Deterministically seed realistic simulated healthcare supply-chain data.
    Uses a fixed random seed (42) for reproducible hackathon demonstrations.
    """
    if not force_reset and db.query(Facility).count() > 0:
        return {"status": 0, "facilities": db.query(Facility).count()}

    if force_reset:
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

    rng = random.Random(42)
    today = date.today()

    # 1. Facilities (12 facilities with realistic coordinates in the North/Central India region)
    facilities_data = [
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

    facilities: List[Facility] = []
    for name, code, ftype, addr, lat, lon, cap in facilities_data:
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

    # 2. Users (4 RBAC roles)
    # Local Development / Demo Seed Only (disabled in production): these
    # demo credentials are created only by seed_database(), which the app
    # lifespan never invokes in production unless ALLOW_DEMO_SEED=true.
    users_data = [
        ("System Operations Lead", "sysadmin@zeroout.ai", "ZeroOutAdmin!26", ROLE_SYSTEM_ADMIN, None),
        ("Network Command Lead", "network@zeroout.ai", "ZeroOutNetwork!26", ROLE_NETWORK_ADMIN, None),
        ("Facility A Operations", "manager.a@zeroout.ai", "ZeroOutFacility!26", ROLE_FACILITY_MANAGER, facilities[0].id),
        ("Supply Procurement Lead", "procurement@zeroout.ai", "ZeroOutProcure!26", ROLE_PROCUREMENT_OFFICER, None),
    ]
    users: List[User] = []
    for full_name, email, pwd, role, fac_id in users_data:
        u = User(
            full_name=full_name,
            email=email,
            password_hash=hash_password(pwd),
            role=role,
            facility_id=fac_id,
            is_active=True,
            must_change_password=True,
        )
        db.add(u)
        users.append(u)
    db.flush()

    # 3. Suppliers (6 suppliers)
    suppliers_data = [
        ("MedCore National Supply", "supply@medcoresupply.sim | +91-80-4001-1100", 5),
        ("Vanguard Pharma Logistics", "orders@vanguardpharma.sim | +91-80-4002-2200", 7),
        ("CryoLine Cold-Chain", "coldchain@cryoline.sim | +91-80-4003-3300", 4),
        ("Surya Essential Generics", "desk@suryaessential.sim | +91-80-4004-4400", 10),
        ("PrimeCare Clinical Depots", "dispatch@primecaredepots.sim | +91-80-4005-5500", 6),
        ("RapidMed Emergency Supply", "urgent@rapidmedsupply.sim | +91-80-4006-6600", 3),
    ]
    suppliers: List[Supplier] = []
    for sname, contact, lead in suppliers_data:
        s = Supplier(
            supplier_name=sname,
            contact_information=contact,
            average_lead_time_days=lead,
            is_active=True,
        )
        db.add(s)
        suppliers.append(s)
    db.flush()

    # 4. Medicines (32 essential medicines, including MED-X and MED-Y for demo scenarios)
    medicines_data = [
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

    medicines: List[Medicine] = []
    for mname, gname, mcode, cat, unit, crit, safety, price, storage in medicines_data:
        m = Medicine(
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
        db.add(m)
        medicines.append(m)
    db.flush()

    med_x = medicines[0]
    med_y = medicines[1]

    # 5. Inventory, Batches, and Consumption History
    inventories_map: Dict[Tuple[int, int], Inventory] = {}

    def add_inventory_with_batches(
        fac: Facility,
        med: Medicine,
        batch_specs: List[Tuple[str, int, int, int]],  # (suffix, qty, mfg_days_ago, exp_days_from_now)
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

    # Scenario 1: Medicine X (Redistribution Demo)
    # Facility A: 5 units, avg consumption 2/day
    add_inventory_with_batches(facilities[0], med_x, [("B01", 5, 90, 180)])
    # Facility B: 100 units, avg consumption 5/day, safety stock 10 -> large transferable surplus!
    add_inventory_with_batches(facilities[1], med_x, [("B01", 40, 120, 40), ("B02", 60, 60, 210)])
    # Facility C: 20 units, avg consumption 3/day
    add_inventory_with_batches(facilities[2], med_x, [("B01", 20, 100, 150)])

    # Scenario 2: Medicine Y (No Donor Surplus -> Procurement Demo)
    # Facility A: 4 units, avg consumption 3/day (Critical)
    add_inventory_with_batches(facilities[0], med_y, [("B01", 4, 80, 120)])
    # Facility B: 16 units (safety stock 15 -> only 1 unit above safety, not enough to help)
    add_inventory_with_batches(facilities[1], med_y, [("B01", 16, 90, 160)])
    # Facility C: 10 units (below safety stock 15)
    add_inventory_with_batches(facilities[2], med_y, [("B01", 10, 70, 140)])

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
                add_inventory_with_batches(fac, med, [("B01", qty1, 100, 150)])
            elif profile in (0, 1):  # Low / shortage risk
                qty1 = max(3, int(med.minimum_safety_stock * rng.uniform(0.2, 0.6)))
                add_inventory_with_batches(fac, med, [("B01", qty1, 110, rng.randint(60, 180))])
            elif profile in (2, 3):  # Surplus at depots/large hospitals
                qty1 = int(med.minimum_safety_stock * rng.uniform(2.5, 4.5))
                qty2 = int(med.minimum_safety_stock * rng.uniform(1.5, 2.5))
                exp1 = rng.randint(22, 42) if profile == 2 else rng.randint(120, 260)
                add_inventory_with_batches(
                    fac,
                    med,
                    [("B01", qty1, 180, exp1), ("B02", qty2, 45, rng.randint(200, 360))],
                )
            elif profile == 4:  # Includes an expired or critical-expiry batch
                exp_days = -5 if (f_idx + m_idx) % 2 == 0 else rng.randint(5, 14)
                qty_exp = rng.randint(8, 25)
                qty_safe = int(med.minimum_safety_stock * rng.uniform(1.2, 2.0))
                add_inventory_with_batches(
                    fac,
                    med,
                    [("EXP", qty_exp, 300, exp_days), ("B02", qty_safe, 60, rng.randint(140, 280))],
                )
            else:  # Healthy balanced stock
                qty1 = int(med.minimum_safety_stock * rng.uniform(1.3, 2.4))
                add_inventory_with_batches(fac, med, [("B01", qty1, 90, rng.randint(90, 300))])

    db.flush()

    # 6. Consumption History (180 days for core facility-medicine pairs, deterministic)
    consumption_rows: List[ConsumptionHistory] = []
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
            base_demand = max(1.0, round(med_obj.minimum_safety_stock / rng.uniform(6.0, 14.0), 1))

        # For primary demo facilities (A, B, C, D, E) and first 12 medicines, generate full 180-day series
        # For others, generate 45-day series to keep seed fast & compact
        num_days = days_history if (fac_id <= facilities[4].id and med_id <= medicines[11].id) else 45

        for d_offset in range(num_days, 0, -1):
            c_date = today - timedelta(days=d_offset)
            # Keep exact deterministic mean for MED-X and MED-Y demo pairs
            if med_id in (med_x.id, med_y.id) and fac_id in (facilities[0].id, facilities[1].id, facilities[2].id):
                qty = int(round(base_demand))
            else:
                # Slight upward trend + weekend dip + noise
                trend_factor = 1.0 + (0.12 * (num_days - d_offset) / max(1, num_days))
                weekday_factor = 0.85 if c_date.weekday() >= 5 else 1.05
                noise = rng.uniform(0.75, 1.25)
                qty = max(0, int(round(base_demand * trend_factor * weekday_factor * noise)))

            consumption_rows.append(
                ConsumptionHistory(
                    facility_id=fac_id,
                    medicine_id=med_id,
                    consumption_date=c_date,
                    quantity_consumed=qty,
                )
            )

    db.bulk_save_objects(consumption_rows)
    db.flush()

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
        must_change_password=False,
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
) -> Dict[str, int | str]:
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
