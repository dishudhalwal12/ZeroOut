"""Typed inputs/outputs for redistribution optimization.

Dataclasses describing one donor batch option, one receiver need, and
one optimized transfer plan, plus the edge/allocation tuple aliases
shared by the CBC solver module (``_solver``) and the public
``optimization`` module. Kept dependency-free so either module can
import these types without a cycle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# (donor_idx, receiver_idx, distance_km, transport_days, days_to_expiry)
EdgeTuple = tuple[int, int, float, float, int]
# (donor_idx, receiver_idx, quantity, distance_km, transport_days)
AllocationTuple = tuple[int, int, int, float, float]


@dataclass
class DonorBatchOption:
    """One donor facility batch: eligible surplus above safety+7d reserve,
    batch quantity/expiry/storage, geo position."""

    facility_id: int
    facility_name: str
    latitude: float
    longitude: float
    total_usable_stock: int
    safety_stock: int
    eligible_surplus: int
    batch_id: int
    batch_number: str
    batch_quantity: int
    batch_expiry_date: date
    storage_requirements: str


@dataclass
class ReceiverNeed:
    """One receiver facility need: usable stock, safety stock, daily demand,
    requirement quantity, storage, geo position."""

    facility_id: int
    facility_name: str
    latitude: float
    longitude: float
    usable_stock: int
    safety_stock: int
    daily_demand: float
    requirement_qty: int
    storage_requirements: str


@dataclass
class OptimizedTransferPlan:
    """Validated allocation with donor/receiver before-after stock,
    distance/transit, expiry validation, benefit, priority."""

    source_facility_id: int
    source_facility_name: str
    destination_facility_id: int
    destination_facility_name: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    recommended_quantity: int
    distance_km: float
    estimated_transport_days: float
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int
    receiver_stock_before: int
    receiver_stock_after: int
    expiry_validation: str
    expected_benefit: str
    validation_status: str
    reason: str
    priority: str
