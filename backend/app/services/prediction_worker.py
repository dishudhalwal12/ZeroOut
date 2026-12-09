import logging
import threading
import uuid
from typing import Callable, Dict, List, Optional, Sequence, TypedDict

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import Prediction
from app.services.predictions_service import run_predictions

logger = logging.getLogger("zeroout.worker")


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


class PredictionBackgroundWorker:
    """Bounded single-worker background runner for prediction jobs."""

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
        self._jobs: Dict[str, PredictionJobStatus] = {}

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
        )

    def get_job(self, job_id: str) -> Optional[PredictionJobStatus]:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._copy_job(job) if job is not None else None

    def list_jobs(self) -> List[PredictionJobStatus]:
        with self._lock:
            return [self._copy_job(job) for job in self._jobs.values()]

    def submit(
        self,
        runner: Callable[[Session], Sequence[object]] = run_predictions,
        session_factory: Callable[[], Session] = SessionLocal,
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
    ) -> Optional[str]:
        """Queue a prediction job and return its job_id (202 Accepted flow).

        If a job is already running, its job_id is returned so callers can
        poll that single in-flight job instead of queueing duplicates.
        """
        job_id = uuid.uuid4().hex
        started = self.trigger(
            session_factory=session_factory,
            runner=runner,
            max_retries=max_retries,
            retry_delay_seconds=retry_delay_seconds,
            force=True,
            job_id=job_id,
        )
        if started:
            return job_id
        with self._lock:
            return self._current_job_id

    def trigger(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        runner: Callable[[Session], Sequence[object]] = run_predictions,
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
        force: bool = False,
        job_id: Optional[str] = None,
    ) -> bool:
        """Start background prediction job if not already running. Returns True if started."""
        with self._lock:
            if self._is_running:
                logger.info("Prediction warmup already running; skipping duplicate trigger.")
                return False
            self._stop_event.clear()
            self._is_running = True
            self._status = "running"
            self._last_error = None
            effective_job_id = job_id or uuid.uuid4().hex
            self._current_job_id = effective_job_id
            self._jobs[effective_job_id] = {
                "job_id": effective_job_id,
                "status": "running",
                "last_count": 0,
                "attempts": 0,
                "last_error": None,
            }
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(session_factory, runner, max_retries, retry_delay_seconds, force, effective_job_id),
                name="zeroout-prediction-warmup",
                daemon=True,
            )
            self._thread.start()
            return True

    def _record_job(self, job_id: Optional[str], **updates: object) -> None:
        if job_id is None:
            return
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for key, value in updates.items():
                if key in job:
                    job[key] = value  # type: ignore[literal-required]

    def _run_loop(
        self,
        session_factory: Callable[[], Session],
        runner: Callable[[Session], Sequence[object]],
        max_retries: int,
        retry_delay_seconds: float,
        force: bool,
        job_id: Optional[str] = None,
    ) -> None:
        attempt = 0
        succeeded = False
        try:
            while attempt <= max_retries and not self._stop_event.is_set():
                attempt += 1
                db: Optional[Session] = None
                try:
                    db = session_factory()
                    if not force and db.query(Prediction).count() > 0:
                        with self._lock:
                            self._last_count = db.query(Prediction).count()
                            self._status = "completed"
                            self._attempts = attempt
                        self._record_job(job_id, status="completed", last_count=self._last_count, attempts=attempt)
                        succeeded = True
                        break

                    preds = runner(db)
                    with self._lock:
                        self._last_count = len(preds)
                        self._status = "completed"
                        self._last_error = None
                        self._attempts = attempt
                    self._record_job(job_id, status="completed", last_count=len(preds), attempts=attempt, last_error=None)
                    succeeded = True
                    logger.info("Background prediction warmup completed (%d predictions).", len(preds))
                    break
                except Exception:
                    # Raw exception detail (which may contain DSNs/driver text)
                    # is logged server-side only; /status exposes a generic text.
                    logger.exception("Background prediction warmup attempt %d failed", attempt)
                    with self._lock:
                        self._last_error = "Prediction warmup failed; see server logs"
                        self._attempts = attempt
                        self._status = "retrying" if attempt <= max_retries else "failed"
                    self._record_job(
                        job_id,
                        status="retrying" if attempt <= max_retries else "failed",
                        attempts=attempt,
                        last_error="Prediction warmup failed; see server logs",
                    )
                    if attempt <= max_retries and not self._stop_event.is_set():
                        self._stop_event.wait(timeout=retry_delay_seconds)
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
        finally:
            with self._lock:
                self._is_running = False

    def wait(self, timeout: Optional[float] = None) -> bool:
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        return not (thread is not None and thread.is_alive())

    def shutdown(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        self.wait(timeout=timeout)


prediction_worker = PredictionBackgroundWorker()
