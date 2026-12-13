"""Job handlers. Each receives (session, job, progress) and returns a JSON-serialisable result."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DatasetImport, EvaluationRun, ProcessingJob, ProjectionSet, Question
from app.models.enums import JobStatus, JobType
from app.services import jobs
from app.services.clustering.service import apply_clustering
from app.services.datasets.importer import import_dataset
from app.services.datasets.parsers import parse_dataset
from app.services.embeddings.service import generate_embeddings
from app.services.evaluation.service import run_evaluation
from app.services.projections.placement import place_new_answers
from app.services.projections.service import compute_projection, create_projection_set

DEFAULT_CLUSTERING = {"algorithm": "hdbscan", "parameters": None}


def _question_ids(session: Session, project_id: uuid.UUID, ids: list[str] | None) -> list[uuid.UUID]:
    if ids:
        return [uuid.UUID(q) for q in ids]
    return list(session.scalars(select(Question.id).where(Question.project_id == project_id).order_by(Question.created_at)))


@jobs.handler(JobType.IMPORT)
def handle_import(session: Session, job: ProcessingJob, progress) -> dict:
    record = session.get(DatasetImport, uuid.UUID(job.payload["import_id"]))
    record.status = JobStatus.RUNNING
    session.commit()
    path = Path(job.payload["path"])
    parsed = parse_dataset(record.filename, path.read_bytes(), record.mapping or None, record.file_format)
    stats = import_dataset(
        session,
        job.project_id,
        parsed,
        import_id=record.id,
        default_language=record.options.get("default_language", "en"),
        duplicate_strategy=record.options.get("duplicate_strategy", "mark"),
        progress=lambda f, m: progress(0.9 * f, m),
        user_id=record.user_id,
        system_name=record.options.get("system_name") or None,
    )
    record.stats, record.errors = {**stats.as_dict(), "dataset_name": parsed.dataset_name}, stats.errors
    record.status, record.completed_at = JobStatus.COMPLETED, datetime.now(UTC)
    session.flush()
    path.unlink(missing_ok=True)
    follow_up = []
    if record.options.get("auto_pipeline", True) and stats.answers_created:
        follow_up.append(
            jobs.enqueue(
                session,
                job.project_id,
                JobType.EMBEDDING,
                {"model": record.options.get("embedding_model"), "question_ids": None, "force": False, "then_project": True},
                job.created_by,
            ).id
        )
    session.commit()
    jobs.dispatch_inline_if_configured(follow_up)
    return {**stats.as_dict(), "message": f"Imported {stats.answers_created} answers", "follow_up_jobs": [str(j) for j in follow_up]}


@jobs.on_failure(JobType.IMPORT)
def import_failed(session: Session, job: ProcessingJob) -> None:
    record = session.get(DatasetImport, uuid.UUID(job.payload["import_id"]))
    if record:
        record.status, record.completed_at = JobStatus.FAILED, datetime.now(UTC)
        record.errors = [{"message": job.error_message}]


@jobs.handler(JobType.EMBEDDING)
def handle_embedding(session: Session, job: ProcessingJob, progress) -> dict:
    from app.services.embeddings.encoders import default_model

    model = job.payload.get("model") or default_model()
    question_ids = _question_ids(session, job.project_id, job.payload.get("question_ids"))
    stats = generate_embeddings(
        session, job.project_id, model, question_ids, force=bool(job.payload.get("force")), progress=progress
    )
    follow_up = []
    placed = 0
    if job.payload.get("then_project"):
        sets = list(
            session.scalars(
                select(ProjectionSet).where(
                    ProjectionSet.project_id == job.project_id,
                    ProjectionSet.embedding_model == model,
                    ProjectionSet.status.in_([JobStatus.COMPLETED, JobStatus.PENDING, JobStatus.RUNNING]),
                )
            )
        )
        # Keep the world stable: answers added later are placed into existing maps, never re-projected.
        for ps in sets:
            if ps.status == JobStatus.COMPLETED:
                placed += place_new_answers(session, ps)
        existing = {ps.question_id for ps in sets}
        for qid in question_ids:
            if qid in existing:
                continue
            ps = create_projection_set(session, job.project_id, [qid], "umap", None, 42, model, job.created_by, clustering=DEFAULT_CLUSTERING)
            follow_up.append(jobs.enqueue(session, job.project_id, JobType.PROJECTION, {"projection_set_id": str(ps.id)}, job.created_by).id)
    session.commit()
    jobs.dispatch_inline_if_configured(follow_up)
    return {
        "model_name": stats.model_name,
        "model_version": stats.model_version,
        "dimensions": stats.dimensions,
        "total": stats.total,
        "generated": stats.generated,
        "skipped": stats.skipped,
        "placed_into_existing_projections": placed,
        "message": f"Generated {stats.generated} embeddings ({stats.skipped} unchanged)" + (f"; placed {placed} new answers into existing maps" if placed else ""),
        "follow_up_jobs": [str(j) for j in follow_up],
    }


@jobs.handler(JobType.PROJECTION)
def handle_projection(session: Session, job: ProcessingJob, progress) -> dict:
    ps = session.get(ProjectionSet, uuid.UUID(job.payload["projection_set_id"]))
    result = compute_projection(session, ps, progress)
    result["message"] = f"{ps.algorithm.upper()} projection v{ps.version}: {ps.point_count} points"
    return result


@jobs.on_failure(JobType.PROJECTION)
def projection_failed(session: Session, job: ProcessingJob) -> None:
    ps = session.get(ProjectionSet, uuid.UUID(job.payload["projection_set_id"]))
    if ps:
        ps.status = JobStatus.FAILED


@jobs.handler(JobType.CLUSTERING)
def handle_clustering(session: Session, job: ProcessingJob, progress) -> dict:
    ps = session.get(ProjectionSet, uuid.UUID(job.payload["projection_set_id"]))
    progress(0.1, "Clustering")
    result = apply_clustering(session, ps, job.payload.get("algorithm", "hdbscan"), job.payload.get("parameters"))
    result["message"] = f"{result['n_clusters']} clusters, {result['n_outliers']} outliers"
    return result


@jobs.handler(JobType.EVALUATION)
def handle_evaluation(session: Session, job: ProcessingJob, progress) -> dict:
    run = session.get(EvaluationRun, uuid.UUID(job.payload["evaluation_run_id"]))
    run.status = JobStatus.RUNNING
    session.commit()
    metrics = run_evaluation(session, run, progress)
    holdout = metrics["holdout"]
    acc = holdout.get("accuracy")
    return {
        "evaluation_run_id": str(run.id),
        "message": f"{metrics['references']} references; holdout accuracy "
        + (f"{acc:.0%} on {holdout['covered']} covered" if acc is not None else "n/a"),
    }


@jobs.on_failure(JobType.EVALUATION)
def evaluation_failed(session: Session, job: ProcessingJob) -> None:
    run = session.get(EvaluationRun, uuid.UUID(job.payload["evaluation_run_id"]))
    if run:
        run.status = JobStatus.FAILED
