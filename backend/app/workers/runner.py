"""Worker process: `python -m app.workers.runner`. Polls the job table and runs one job at a time."""

import signal
import time

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.services import jobs


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    log = get_logger("worker")
    maker = get_sessionmaker()
    with maker() as session:
        recovered = jobs.recover_stale_jobs(session)
    log.info("worker_started", recovered_jobs=recovered)

    stopping = False

    def stop(*_: object) -> None:
        nonlocal stopping
        stopping = True
        log.info("worker_stopping")

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    if settings.embedding_backend == "sentence-transformers":
        # Load the default model once at start-up so the first job does not pay for it.
        try:
            from app.services.embeddings.encoders import default_model, get_encoder

            get_encoder(default_model())
        except Exception as exc:  # noqa: BLE001
            log.warning("model_preload_failed", error=str(exc))

    while not stopping:
        try:
            with maker() as session:
                job_id = jobs.claim_next(session)
            if job_id is not None:
                jobs.execute_job(job_id)
                continue
        except Exception as exc:  # noqa: BLE001
            log.error("worker_loop_error", error=str(exc))
        time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
