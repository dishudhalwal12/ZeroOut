import logging
import threading
import uuid
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, TypedDict

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import Prediction
from app.services.predictions_service import run_predictions

logger = logging.getLogger("zeroout.worker")

MAX_TRACKED_JOBS = 128


class WorkerStatus(TypedDict):
    is_running: bool
    status: str
    last_error: Optional[str]
    last_count: int
    attempts: int
    job_id: Optional[str]


class PredictionJobStatus(TypedDict):
    job_id: str
    status: str
    last_count: int
    attempts: int
    last_error: Optional[str]
    facility_id: Optional[int]
    medicine_id: Optional[int]


@dataclass
class _JobSpec:
    job_id: str
    runner: Callable[[Session], Sequence[object]]
    session_factory: Callable[[], Session]
    max_retries: int
    retry_delay_seconds: float
    force: bool
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    on_complete: Optional[Callable[[int], None]] = None
    on_failure: Optional[Callable[[str], None]] = None


class PredictionBackgroundWorker:
    """Bounded single-threaded runner with per-scope job queueing.

    Jobs are scoped by ``(facility_id, medicine_id)``. A submit for an
    identical scope coalesces onto the in-flight/queued job; a submit for a
    different scope is queued with its own ``job_id`` (never dropped, never
    handed another scope's id) and runs after the current job completes.
    The tracked-jobs map is bounded (oldest completed jobs evicted).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._is_running: bool = False
        self._status: str = "idle"
        self._last_error: Optional[str] = None
        self._last_count: int = 0
        self._attempts: int = 0
        self._current_job_id: Optional[str] = None
        self._current_spec: Optional[_JobSpec] = None
        self._pending: List[_JobSpec] = []
        self._jobs: Dict[str, PredictionJobStatus] = {}

    # -- status ------------------------------------------------------------
    def get_status(self) -> WorkerStatus:
        with self._lock:
            return {
                "is_running": self._is_running,
                "status": self._status,
                "last_error": self._last_error,
                "last_count": self._last_count,
                "attempts": self._attempts,
                "job_id": self._current_job_id,
            }

    @staticmethod
    def _copy_job(job: PredictionJobStatus) -> PredictionJobStatus:
        return PredictionJobStatus(
            job_id=job["job_id"],
            status=job["status"],
            last_count=job["last_count"],
            attempts=job["attempts"],
            last_error=job["last_error"],
            facility_id=job["facility_id"],
            medicine_id=job["medicine_id"],
        )

    def get_job(self, job_id: str) -> Optional[PredictionJobStatus]:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._copy_job(job) if job is not None else None

    def list_jobs(self) -> List[PredictionJobStatus]:
        with self._lock:
            return [self._copy_job(job) for job in self._jobs.values()]

    # -- submission ----------------------------------------------------------
    def _evict_jobs_locked(self) -> None:
        while len(self._jobs) > MAX_TRACKED_JOBS:
            victim: Optional[str] = None
            for candidate_id, job in self._jobs.items():
                if candidate_id != self._current_job_id and job["status"] in (
                    "completed",
                    "failed",
                    "stopped",
                ):
                    victim = candidate_id
                    break
            if victim is None:
                break
            del self._jobs[victim]

    def _register_job_locked(self, spec: _JobSpec, status: str) -> None:
        self._jobs[spec.job_id] = {
            "job_id": spec.job_id,
            "status": status,
            "last_count": 0,
            "attempts": 0,
            "last_error": None,
            "facility_id": spec.facility_id,
            "medicine_id": spec.medicine_id,
        }
        self._evict_jobs_locked()

    def _start_locked(self, spec: _JobSpec) -> None:
        self._stop_event.clear()
        self._is_running = True
        self._status = "running"
        self._last_error = None
        self._current_job_id = spec.job_id
        self._current_spec = spec
        self._thread = threading.Thread(
            target=self._thread_main,
            args=(spec,),
            name="zeroout-prediction-warmup",
            daemon=True,
        )
        self._thread.start()

    def submit(
        self,
        runner: Callable[[Session], Sequence[object]] = run_predictions,
        session_factory: Callable[[], Session] = SessionLocal,
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
        facility_id: Optional[int] = None,
        medicine_id: Optional[int] = None,
        job_id: Optional[str] = None,
        coalesce: bool = True,
        on_complete: Optional[Callable[[int], None]] = None,
        on_failure: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        """Queue a scoped prediction job and return its own job_id.

        Identical-scope submissions coalesce onto the running/queued job
        unless ``coalesce=False`` (DB-backed jobs always run under their own
        persisted id); different-scope submissions are queued (not dropped)
        with a fresh id. ``on_complete``/``on_failure`` fire once with the
        terminal outcome so callers can persist it (e.g. prediction_jobs).
        """
        with self._lock:
            if coalesce:
                active: List[_JobSpec] = []
                if self._current_spec is not None:
                    active.append(self._current_spec)
                active.extend(self._pending)
                for existing in active:
                    if existing.facility_id == facility_id and existing.medicine_id == medicine_id:
                        return existing.job_id
            spec = _JobSpec(
                job_id=job_id or uuid.uuid4().hex,
                runner=runner,
                session_factory=session_factory,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
                force=True,
                facility_id=facility_id,
                medicine_id=medicine_id,
                on_complete=on_complete,
                on_failure=on_failure,
            )
            if self._is_running:
                self._register_job_locked(spec, "queued")
                self._pending.append(spec)
                return spec.job_id
            self._register_job_locked(spec, "running")
            self._start_locked(spec)
            return spec.job_id

    def run_inline(
        self,
        runner: Callable[[Session], Sequence[object]] = run_predictions,
        session_factory: Callable[[], Session] = SessionLocal,
        facility_id: Optional[int] = None,
        medicine_id: Optional[int] = None,
    ) -> PredictionJobStatus:
        """Execute one scoped job synchronously in the caller's thread.

        Serverless path (``VERCEL=1``): Vercel freezes daemon threads
        after a function invocation returns, so a background prediction
        thread may never run to completion. Running inline registers the
        same tracked job (so ``GET /api/predictions/status?job_id=...``
        reports ``completed`` on the first poll) without spawning any
        thread. Non-Vercel callers keep using submit()/trigger().
        """
        spec = _JobSpec(
            job_id=uuid.uuid4().hex,
            runner=runner,
            session_factory=session_factory,
            max_retries=0,
            retry_delay_seconds=0.0,
            force=True,
            facility_id=facility_id,
            medicine_id=medicine_id,
        )
        with self._lock:
            self._stop_event.clear()
            self._is_running = True
            self._status = "running"
            self._last_error = None
            self._current_job_id = spec.job_id
            self._current_spec = spec
            self._register_job_locked(spec, "running")
        try:
            self._execute_spec(spec)
        finally:
            with self._lock:
                self._is_running = False
                self._current_spec = None
        job = self.get_job(spec.job_id)
        if job is None:  # pragma: no cover - defensive: job was just registered
            return PredictionJobStatus(
                job_id=spec.job_id,
                status="failed",
                last_count=0,
                attempts=0,
                last_error="Prediction warmup failed; see server logs",
                facility_id=facility_id,
                medicine_id=medicine_id,
            )
        return job

    def trigger(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        runner: Callable[[Session], Sequence[object]] = run_predictions,
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
        force: bool = False,
        job_id: Optional[str] = None,
        facility_id: Optional[int] = None,
        medicine_id: Optional[int] = None,
    ) -> bool:
        """Start warmup job if idle. Returns True if started, False if busy."""
        with self._lock:
            if self._is_running:
                logger.info("Prediction warmup already running; skipping duplicate trigger.")
                return False
            spec = _JobSpec(
                job_id=job_id or uuid.uuid4().hex,
                runner=runner,
                session_factory=session_factory,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
                force=force,
                facility_id=facility_id,
                medicine_id=medicine_id,
            )
            self._register_job_locked(spec, "running")
            self._start_locked(spec)
            return True

    def _record_job(self, job_id: Optional[str], **updates: object) -> None:
        if job_id is None:
            return
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            status_value = updates.get("status")
            if isinstance(status_value, str):
                job["status"] = status_value
            count_value = updates.get("last_count")
            if isinstance(count_value, int) and not isinstance(count_value, bool):
                job["last_count"] = count_value
            attempts_value = updates.get("attempts")
            if isinstance(attempts_value, int) and not isinstance(attempts_value, bool):
                job["attempts"] = attempts_value
            if "last_error" in updates:
                error_value = updates["last_error"]
                job["last_error"] = error_value if isinstance(error_value, str) or error_value is None else job["last_error"]

    # -- execution -----------------------------------------------------------
    def _thread_main(self, first: _JobSpec) -> None:
        spec: Optional[_JobSpec] = first
        while spec is not None:
            self._execute_spec(spec)
            with self._lock:
                if self._stop_event.is_set() or not self._pending:
                    self._is_running = False
                    self._current_spec = None
                    # Keep _current_job_id pointing at the last job for status polls.
                    return
                spec = self._pending.pop(0)
                self._current_spec = spec
                self._current_job_id = spec.job_id
                self._status = "running"
                self._last_error = None
            self._record_job(spec.job_id, status="running")

    def _execute_spec(self, spec: _JobSpec) -> None:
        job_id = spec.job_id
        attempt = 0
        succeeded = False
        while attempt <= spec.max_retries and not self._stop_event.is_set():
            attempt += 1
            db: Optional[Session] = None
            try:
                db = spec.session_factory()
                if not spec.force and db.query(Prediction).count() > 0:
                    with self._lock:
                        self._last_count = db.query(Prediction).count()
                        self._status = "completed"
                        self._attempts = attempt
                    self._record_job(job_id, status="completed", last_count=self._last_count, attempts=attempt)
                    succeeded = True
                    self._notify_complete(spec, self._last_count)
                    break

                preds = spec.runner(db)
                with self._lock:
                    self._last_count = len(preds)
                    self._status = "completed"
                    self._last_error = None
                    self._attempts = attempt
                self._record_job(job_id, status="completed", last_count=len(preds), attempts=attempt, last_error=None)
                succeeded = True
                self._notify_complete(spec, len(preds))
                logger.info("Background prediction job completed (%d predictions).", len(preds))
                break
            except Exception:
                # Raw exception detail (which may contain DSNs/driver text)
                # is logged server-side only; /status exposes a generic text.
                logger.exception("Background prediction job attempt %d failed", attempt)
                with self._lock:
                    self._last_error = "Prediction warmup failed; see server logs"
                    self._attempts = attempt
                    self._status = "retrying" if attempt <= spec.max_retries else "failed"
                self._record_job(
                    job_id,
                    status="retrying" if attempt <= spec.max_retries else "failed",
                    attempts=attempt,
                    last_error="Prediction warmup failed; see server logs",
                )
                if attempt <= spec.max_retries and not self._stop_event.is_set():
                    self._stop_event.wait(timeout=spec.retry_delay_seconds)
            finally:
                if db is not None:
                    db.close()

        if not succeeded:
            with self._lock:
                if self._stop_event.is_set():
                    self._status = "stopped"
                else:
                    self._status = "failed"
            self._record_job(job_id, status=self._status)
            self._notify_failure(spec)

    @staticmethod
    def _notify_complete(spec: _JobSpec, count: int) -> None:
        if spec.on_complete is None:
            return
        try:
            spec.on_complete(count)
        except Exception:
            logger.exception("Prediction job completion callback failed")

    @staticmethod
    def _notify_failure(spec: _JobSpec) -> None:
        if spec.on_failure is None:
            return
        try:
            spec.on_failure("Prediction job failed; see server logs")
        except Exception:
            logger.exception("Prediction job failure callback failed")

    def wait(self, timeout: Optional[float] = None) -> bool:
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        return not (thread is not None and thread.is_alive())

    def shutdown(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        self.wait(timeout=timeout)


prediction_worker = PredictionBackgroundWorker()
