"""Shared FastAPI query-parameter aliases for bounded list endpoints.

Every list endpoint paginates through these aliases so bounds live in one
place; handlers keep their exact per-endpoint defaults (`= 200`, `= 500`,
`= 2000`, `= 100`) beside the alias because FastAPI requires the default
at the parameter, not inside `Annotated`."""

from typing import Annotated

from fastapi import Query

# Standard bounded pagination (default 200 rows, max 1000).
Limit200 = Annotated[int, Query(ge=1, le=1000)]
# Predictions list (default 500 rows, max 2000).
Limit500 = Annotated[int, Query(ge=1, le=2000)]
# Reports/summary + CSV export (default 2000 rows, max 5000).
Limit2000 = Annotated[int, Query(ge=1, le=5000)]
# Alerts list (default 100 rows, max 1000).
Limit100 = Annotated[int, Query(ge=1, le=1000)]
# Zero-based offset shared by every paginated list.
Offset = Annotated[int, Query(ge=0)]
