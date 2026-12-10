"""Prediction job execution engine (extracted from prediction_worker).

Runs one _JobSpec with bounded retries/backoff on the worker thread:
each attempt opens a fresh session via the spec's session factory, skips
work when predictions already exist (unless forced), records outcomes on
the worker, and notifies completion/failure callbacks. Raw exception
detail is logged server-side only; tracked job status exposes generic
error text (CWE-209).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.models import Prediction
from app.services.prediction_job_types import _JobSpec

if TYPE_CHECKING:
    from app.services.prediction_worker import PredictionBackgroundWorker

logger = logging.getLogger("zeroout.worker")


def thread_main(worker: PredictionBackgroundWorker, first: _JobSpec) -> None:
    """Execute the first spec, then drain queued specs in submission order."""
    spec: _JobSpec | None = first
    while spec is not None:
        worker._execute_spec(spec)
        with worker._lock:
            if worker._stop_event.is_set() or not worker._pending:
                worker._is_running = False
                worker._current_spec = None
                # Keep _current_job_id pointing at the last job for status polls.
                return
            spec = worker._pending.pop(0)
            worker._current_spec = spec
            worker._current_job_id = spec.job_id
            worker._status = "running"
            worker._last_error = None
        worker._record_job(spec.job_id, status="running")

def execute_spec(worker: PredictionBackgroundWorker, spec: _JobSpec) -> None:
    """Run one spec with retries/backoff, notify callbacks, and record the outcome."""
    job_id = spec.job_id
    attempt = 0
    succeeded = False
    while attempt <= spec.max_retries and not worker._stop_event.is_set():
        attempt += 1
        db: Session | None = None
        try:
            db = spec.session_factory()
            if not spec.force and db.query(Prediction).count() > 0:
                with worker._lock:
                    worker._last_count = db.query(Prediction).count()
                    worker._status = "completed"
                    worker._attempts = attempt
                worker._record_job(job_id, status="completed", last_count=worker._last_count, attempts=attempt)
                succeeded = True
                worker._notify_complete(spec, worker._last_count)
                break

            preds = spec.runner(db)
            with worker._lock:
                worker._last_count = len(preds)
                worker._status = "completed"
                worker._last_error = None
                worker._attempts = attempt
            worker._record_job(job_id, status="completed", last_count=len(preds), attempts=attempt, last_error=None)
            succeeded = True
            worker._notify_complete(spec, len(preds))
            logger.info("Background prediction job completed (%d predictions).", len(preds))
            break
        except Exception:
            # Raw exception detail (which may contain DSNs/driver text)
            # is logged server-side only; /status exposes a generic text.
            logger.exception("Background prediction job attempt %d failed", attempt)
            with worker._lock:
                worker._last_error = "Prediction warmup failed; see server logs"
                worker._attempts = attempt
                worker._status = "retrying" if attempt <= spec.max_retries else "failed"
            worker._record_job(
                job_id,
                status="retrying" if attempt <= spec.max_retries else "failed",
                attempts=attempt,
                last_error="Prediction warmup failed; see server logs",
            )
            if attempt <= spec.max_retries and not worker._stop_event.is_set():
                worker._stop_event.wait(timeout=spec.retry_delay_seconds)
        finally:
            if db is not None:
                db.close()

    if not succeeded:
        with worker._lock:
            if worker._stop_event.is_set():
                worker._status = "stopped"
            else:
                worker._status = "failed"
        worker._record_job(job_id, status=worker._status)
        worker._notify_failure(spec)

