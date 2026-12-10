"""Job/status types for the prediction background worker (extracted)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypedDict

from sqlalchemy.orm import Session


class WorkerStatus(TypedDict):
    is_running: bool
    status: str
    last_error: str | None
    last_count: int
    attempts: int
    job_id: str | None


class PredictionJobStatus(TypedDict):
    job_id: str
    status: str
    last_count: int
    attempts: int
    last_error: str | None
    facility_id: int | None
    medicine_id: int | None


@dataclass
class _JobSpec:
    job_id: str
    runner: Callable[[Session], Sequence[object]]
    session_factory: Callable[[], Session]
    max_retries: int
    retry_delay_seconds: float
    force: bool
    facility_id: int | None = None
    medicine_id: int | None = None
    on_complete: Callable[[int], None] | None = None
    on_failure: Callable[[str], None] | None = None


