"""Database-backed job queue.

Jobs are rows in `processing_jobs`. The API enqueues; the worker process (`python -m app.workers.runner`) claims
pending jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, so several workers can run without double-processing.
No broker is needed: Postgres is already there and the job volume is small (expensive but infrequent ML tasks).
"""

from __future__ import annotations

import threading
import traceback
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.logging import get_logger
from app.models import ProcessingJob
from app.models.enums import JobStatus, JobType

log = get_logger(__name__)

Handler = Callable[[Session, ProcessingJob, Callable[[float, str], None]], dict[str, Any]]
_handlers: dict[JobType, Handler] = {}


def handler(job_type: JobType) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _handlers[job_type] = fn
        return fn

    return register


def enqueue(
    session: Session,
    project_id: uuid.UUID,
    job_type: JobType,
    payload: dict[str, Any],
    user_id: uuid.UUID | None = None,
    message: str | None = None,
) -> ProcessingJob:
    job = ProcessingJob(
        id=uuid.uuid4(),
        project_id=project_id,
        job_type=job_type,
        payload=payload,
        created_by=user_id,
        status=JobStatus.PENDING,
        message=message or "Waiting for a worker",
    )
    session.add(job)
    session.flush()
    return job


def dispatch_inline_if_configured(job_ids: list[uuid.UUID]) -> None:
    """In tests (LANTERN_RUN_JOBS_INLINE=true) run jobs synchronously right after the request commits."""
    if get_settings().run_jobs_inline:
        for job_id in job_ids:
            execute_job(job_id)


def _progress_updater(job_id: uuid.UUID) -> Callable[[float, str], None]:
    maker = get_sessionmaker()

    def update_progress(fraction: float, message: str) -> None:
        with maker() as s:
            s.execute(
                update(ProcessingJob)
                .where(ProcessingJob.id == job_id)
                .values(progress=max(0.0, min(1.0, float(fraction))), message=message[:500])
            )
            s.commit()

    return update_progress


def claim_next(session: Session) -> uuid.UUID | None:
    job = session.scalars(
        select(ProcessingJob)
        .where(ProcessingJob.status == JobStatus.PENDING)
        .order_by(ProcessingJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if job is None:
        return None
    job.status = JobStatus.RUNNING
    job.started_at = datetime.now(UTC)
    job.attempts += 1
    job.message = "Started"
    session.commit()
    return job.id


def execute_job(job_id: uuid.UUID) -> None:
    import app.workers.handlers  # noqa: F401  (registers handlers)

    maker = get_sessionmaker()
    with maker() as session:
        job = session.get(ProcessingJob, job_id)
        if job is None:
            return
        if job.status == JobStatus.PENDING:
            job.status, job.started_at, job.attempts = JobStatus.RUNNING, datetime.now(UTC), job.attempts + 1
            session.commit()
        fn = _handlers.get(job.job_type)
        bound = log.bind(job_id=str(job.id), job_type=job.job_type.value, project_id=str(job.project_id))
        bound.info("job_started")
        try:
            if fn is None:
                raise RuntimeError(f"No handler for job type {job.job_type}")
            result = fn(session, job, _progress_updater(job.id))
            session.commit()
            session.refresh(job)
            if job.status == JobStatus.CANCELLED:
                return
            job.status, job.progress, job.result = JobStatus.COMPLETED, 1.0, result or {}
            job.message = (result or {}).get("message", "Completed")
            job.completed_at = datetime.now(UTC)
            session.commit()
            bound.info("job_completed")
        except Exception as exc:  # noqa: BLE001 - every failure must be recorded on the job
            session.rollback()
            job = session.get(ProcessingJob, job_id)
            job.status = JobStatus.FAILED
            job.error_message = f"{type(exc).__name__}: {exc}"[:4000]
            job.message = "Failed"
            job.completed_at = datetime.now(UTC)
            session.commit()
            bound.error("job_failed", error=str(exc), traceback=traceback.format_exc())
            on_fail = _failure_hooks.get(job.job_type)
            if on_fail:
                try:
                    on_fail(session, job)
                    session.commit()
                except Exception:  # noqa: BLE001
                    session.rollback()


_failure_hooks: dict[JobType, Callable[[Session, ProcessingJob], None]] = {}


def on_failure(job_type: JobType) -> Callable:
    def register(fn: Callable[[Session, ProcessingJob], None]) -> Callable:
        _failure_hooks[job_type] = fn
        return fn

    return register


def recover_stale_jobs(session: Session) -> int:
    """Jobs left RUNNING by a crashed worker: retry once, then mark failed."""
    stale = list(session.scalars(select(ProcessingJob).where(ProcessingJob.status == JobStatus.RUNNING)))
    for job in stale:
        if job.attempts < 2:
            job.status, job.message = JobStatus.PENDING, "Re-queued after worker restart"
        else:
            job.status, job.error_message = JobStatus.FAILED, "Worker stopped while the job was running"
            job.completed_at = datetime.now(UTC)
    session.commit()
    return len(stale)


class EmbeddedWorker(threading.Thread):
    """Optional in-process worker thread (LANTERN_EMBEDDED_WORKER=true) for single-process deployments."""

    def __init__(self, poll_seconds: float):
        super().__init__(daemon=True, name="lantern-worker")
        self.poll_seconds = poll_seconds
        self.stop_event = threading.Event()

    def run(self) -> None:
        maker = get_sessionmaker()
        while not self.stop_event.is_set():
            try:
                with maker() as session:
                    job_id = claim_next(session)
                if job_id:
                    execute_job(job_id)
                    continue
            except Exception as exc:  # noqa: BLE001
                log.error("worker_loop_error", error=str(exc))
            self.stop_event.wait(self.poll_seconds)
