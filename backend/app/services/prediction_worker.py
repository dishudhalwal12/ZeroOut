import logging
import threading

from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import Prediction
from app.services.intelligence_service import run_predictions

logger = logging.getLogger("zeroout.worker")


class PredictionBackgroundWorker:
    """Bounded single-worker background runner for initial prediction warmup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._is_running: bool = False
        self._status: str = "idle"
        self._last_error: Optional[str] = None
        self._last_count: int = 0
        self._attempts: int = 0

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "is_running": self._is_running,
                "status": self._status,
                "last_error": self._last_error,
                "last_count": self._last_count,
                "attempts": self._attempts,
            }

    def trigger(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        runner: Callable[[Session], list] = run_predictions,
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
        force: bool = False,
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
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(session_factory, runner, max_retries, retry_delay_seconds, force),
                name="zeroout-prediction-warmup",
                daemon=True,
            )
            self._thread.start()
            return True

    def _run_loop(
        self,
        session_factory: Callable[[], Session],
        runner: Callable[[Session], list],
        max_retries: int,
        retry_delay_seconds: float,
        force: bool,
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
                        succeeded = True
                        break

                    preds = runner(db)
                    with self._lock:
                        self._last_count = len(preds)
                        self._status = "completed"
                        self._last_error = None
                        self._attempts = attempt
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
