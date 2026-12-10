"""Multi-criteria supplier scoring + OR-Tools weight sensitivity proofs."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.algorithms.optimization import DonorBatchOption, ReceiverNeed, optimize_redistribution
from app.algorithms.procurement import score_suppliers, supplier_rationale


def _supplier(sid, name, lead, price, reliability, moq, active=True):
    return SimpleNamespace(
        id=sid,
        supplier_name=name,
        average_lead_time_days=lead,
        price_factor=price,
        reliability_score=reliability,
        min_order_quantity=moq,
        is_active=active,
    )


SUPPLIERS = [
    _supplier(1, "FastExpensive", lead=3, price=1.4, reliability=70, moq=10),
    _supplier(2, "CheapSlow", lead=12, price=0.8, reliability=75, moq=20),
    _supplier(3, "BalancedReliable", lead=6, price=1.0, reliability=95, moq=50),
    _supplier(4, "InactiveBest", lead=1, price=0.5, reliability=99, moq=1, active=False),
]


def test_default_weights_pick_balanced_supplier_and_exclude_inactive():
    ranked = score_suppliers(SUPPLIERS, quantity=100)
    assert [s.supplier_id for s in ranked] == [3, 1, 2] or ranked[0].supplier_id == 3
    assert ranked[0].supplier_id == 3
    assert all(s.supplier_id != 4 for s in ranked)
    assert ranked[0].score > ranked[-1].score


def test_lead_only_weights_pick_fastest():
    ranked = score_suppliers(SUPPLIERS, quantity=100, weights=(1.0, 0.0, 0.0))
    assert ranked[0].supplier_id == 1


def test_price_only_weights_pick_cheapest():
    ranked = score_suppliers(SUPPLIERS, quantity=100, weights=(0.0, 1.0, 0.0))
    assert ranked[0].supplier_id == 2


def test_reliability_weights_pick_most_reliable():
    ranked = score_suppliers(SUPPLIERS, quantity=100, weights=(0.0, 0.0, 1.0))
    assert ranked[0].supplier_id == 3


def test_moq_fit_rewards_suppliers_that_can_fill_small_orders():
    # Tiny order: FastExpensive (MOQ 10) beats BalancedReliable (MOQ 50) on
    # the reliability/MOQ component despite lower reliability.
    small = score_suppliers(SUPPLIERS, quantity=10, weights=(0.0, 0.0, 1.0))
    by_id = {s.supplier_id: s for s in small}
    assert by_id[1].moq_fit == 1.0
    assert by_id[3].moq_fit == pytest.approx(0.2)


def test_zero_weights_rejected():
    with pytest.raises(ValueError):
        score_suppliers(SUPPLIERS, quantity=10, weights=(0.0, 0.0, 0.0))


def test_supplier_rationale_is_transparent():
    ranked = score_suppliers(SUPPLIERS, quantity=100)
    text = supplier_rationale(ranked[0])
    assert ranked[0].supplier_name in text
    assert "score=" in text and "lead" in text and "MOQ=" in text


def _donor(fac_id, lat, lon, surplus, batch_qty):
    return DonorBatchOption(
        facility_id=fac_id,
        facility_name=f"Facility {fac_id}",
        latitude=lat,
        longitude=lon,
        total_usable_stock=surplus + 10,
        safety_stock=10,
        eligible_surplus=surplus,
        batch_id=fac_id,
        batch_number=f"B-{fac_id}",
        batch_quantity=batch_qty,
        batch_expiry_date=date.today() + timedelta(days=200),
        storage_requirements="Room Temperature (15-25C)",
    )


def _receiver():
    return ReceiverNeed(
        facility_id=99,
        facility_name="Receiver",
        latitude=28.6,
        longitude=77.2,
        usable_stock=0,
        safety_stock=10,
        daily_demand=2.0,
        requirement_qty=50,
        storage_requirements="Room Temperature (15-25C)",
    )


def test_ortools_transport_weight_prefers_near_donor():
    donors = [_donor(1, 28.61, 77.21, 30, 30), _donor(2, 26.9, 75.8, 100, 100)]
    plan = optimize_redistribution(
        donors,
        [_receiver()],
        date.today(),
        weight_transport_cost=100.0,
        weight_unmet_demand=0.0,
        weight_expiry_saving=0.0,
    )
    total = sum(p.recommended_quantity for p in plan)
    # Prohibitive transport cost: solver leaves demand unmet rather than
    # shipping from the far donor; anything it does ship comes from near.
    assert all(p.source_facility_id == 1 for p in plan)
    assert total <= 30


def test_ortools_unmet_weight_fulfills_from_both_donors():
    # Each batch alone (30 units) cannot cover the 50-unit requirement.
    donors = [_donor(1, 28.61, 77.21, 30, 30), _donor(2, 26.9, 75.8, 100, 30)]
    plan = optimize_redistribution(
        donors,
        [_receiver()],
        date.today(),
        weight_transport_cost=0.0,
        weight_unmet_demand=100.0,
        weight_expiry_saving=0.0,
    )
    total = sum(p.recommended_quantity for p in plan)
    assert total == 50
    assert {p.source_facility_id for p in plan} == {1, 2}
