"""Bounded local work queue with persistent stage and cancellation state."""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, RLock

from testrepair.persistence import AnalysisStore
from testrepair.pipeline.control import checkpoint, controlled_operation
from testrepair.pipeline.external_runner import execution_redactor


class Conflict(RuntimeError):
    pass


class QueueUnavailable(RuntimeError):
    pass


def _activity(task: str, state: str, stage: str, error: str | None = None) -> dict:
    return {"task": task, "state": state, "stage": stage, "error": error,
            "updated_at": datetime.now(UTC).isoformat()}


@contextmanager
def storage_lock(directory: Path) -> Iterator[None]:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / ".api.lock"
    if path.resolve() != path:
        raise ValueError("The API lock path must be unlinked.")
    with path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            acquire()
        except OSError:
            raise RuntimeError("Another local API is already using this storage directory.") from None
        yield


@dataclass
class Job:
    task: str
    cancel: Event = field(default_factory=Event)
    stage: str = "queued"
    future: Future | None = None

    @property
    def can_cancel(self) -> bool:
        return self.task in {"analyze", "validate"}


class Jobs:
    def __init__(self, store: AnalysisStore, *, workers: int = 2, capacity: int = 8) -> None:
        self.store = store
        self._lock = RLock()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="testrepair")
        self._capacity = capacity
        self._active: dict[str, Job] = {}
        self._closed = False
        store.recover_activity()

    def submit(
        self, task: str, operation: Callable[[str], dict], *, analysis_id: str | None = None,
        reserve: Callable[[dict], str] | None = None,
    ) -> dict:
        with self._lock:
            if self._closed or len(self._active) >= self._capacity:
                raise QueueUnavailable("The local operation queue is full or shutting down.")
            activity = _activity(task, "queued", "queued")
            if analysis_id is None:
                if reserve is None:
                    raise ValueError("An analysis reservation is required.")
                analysis_id = reserve(activity)
            else:
                self._check_idle(analysis_id)
                self.store.update_analysis(analysis_id, activity=activity)
            job = self._active[analysis_id] = Job(task)
            job.future = self._pool.submit(self._run, analysis_id, job, operation)
            return self.store.analysis_status(analysis_id)

    def _check_idle(self, analysis_id: str) -> None:
        row = self.store.analysis_status(analysis_id)
        if analysis_id in self._active or row["status"] == "running":
            raise Conflict("An operation is already running for this analysis.")

    @contextmanager
    def idle(self, analysis_id: str) -> Iterator[None]:
        with self._lock:
            self._check_idle(analysis_id)
            yield

    def _publish(self, analysis_id: str, job: Job, stage: str) -> None:
        with self._lock:
            if not job.cancel.is_set():
                job.stage = stage
                self.store.update_analysis(analysis_id, activity=_activity(job.task, "running", stage))

    def _finish(self, analysis_id: str, job: Job, state: str, error: str | None = None) -> None:
        updates = {"activity": _activity(job.task, state, job.stage, error)}
        if job.task == "analyze" and state != "completed":
            updates.update(status="cancelled" if state == "cancelled" else "failed", error=error)
        try:
            self.store.update_analysis(analysis_id, **updates)
        finally:
            self._active.pop(analysis_id, None)

    def _run(self, analysis_id: str, job: Job, operation: Callable[[str], dict]) -> None:
        state, error = "completed", None
        try:
            with controlled_operation(job.cancel, lambda stage: self._publish(analysis_id, job, stage)):
                checkpoint()
                self._publish(analysis_id, job, job.task)
                result = operation(analysis_id)
                checkpoint()
            if job.task == "analyze" and result["technical_status"] not in {"tests_passed", "tests_failed"}:
                state, error = "failed", result.get("error")
            if job.task == "validate" and result.get("status") != "passed":
                state, error = "failed", result.get("error")
        except KeyboardInterrupt:
            state, error = "cancelled", None
        except (ValueError, OSError, RuntimeError, LookupError) as exc:
            state, error = "failed", execution_redactor().text(str(exc))[:1024]
        except Exception:
            state, error = "failed", "The local operation could not finish."
        with self._lock:
            if job.cancel.is_set():
                state, error = "cancelled", None
            self._finish(analysis_id, job, state, error)

    def cancel(self, analysis_id: str) -> dict:
        with self._lock:
            self.store.analysis_status(analysis_id)
            job = self._active.get(analysis_id)
            if job is None or not job.can_cancel:
                raise Conflict("There is no cancellable operation for this analysis.")
            job.cancel.set()
            if job.future and job.future.cancel():
                self._finish(analysis_id, job, "cancelled")
            else:
                self.store.update_analysis(analysis_id, activity=_activity(job.task, "cancelling", job.stage))
            return self.store.analysis_status(analysis_id)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for analysis_id, job in tuple(self._active.items()):
                if job.stage == "queued" and job.future and job.future.cancel():
                    self._finish(analysis_id, job, "cancelled")
                elif job.can_cancel:
                    job.cancel.set()
        self._pool.shutdown(wait=True)
