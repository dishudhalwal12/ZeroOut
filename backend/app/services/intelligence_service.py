"""Thin facade over the focused domain intelligence services.

Existing imports (``from app.services.intelligence_service import ...``)
keep working; new code should import from the domain modules directly:
``predictions_service``, ``expiry_service``, ``redistribution_service``,
``procurement_service`` and ``simulation_service``.
"""

from app.services._common import (
    _get_incoming_orders,
    get_average_lead_time,
    get_incoming_orders,
    get_usable_stock,
    get_usable_stock_map,
)
from app.services.expiry_service import (
    EXPIRY_CACHE_TTL_SECONDS,
    _expiry_overview_cache,
    bump_data_version,
    get_data_version,
    get_expiry_overview,
    invalidate_expiry_cache,
)
from app.services.predictions_service import run_predictions
from app.services.procurement_service import analyze_procurement
from app.services.redistribution_service import analyze_redistribution
from app.services.simulation_service import run_simulation

__all__ = [
    "EXPIRY_CACHE_TTL_SECONDS",
    "_expiry_overview_cache",
    "_get_incoming_orders",
    "analyze_procurement",
    "analyze_redistribution",
    "bump_data_version",
    "get_average_lead_time",
    "get_data_version",
    "get_expiry_overview",
    "get_incoming_orders",
    "get_usable_stock",
    "get_usable_stock_map",
    "invalidate_expiry_cache",
    "run_predictions",
    "run_simulation",
]
