"""Embeddings, semantic search, projections, clustering and processing jobs."""

import uuid

import numpy as np
from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import DB, Annotator, CurrentUser, Owner, Viewer
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.core.text import embedding_text
from app.models import (
    Answer,
    DatasetImport,
    Embedding,
    ProcessingJob,
    ProjectionPoint,
    ProjectionSet,
    Question,
)
from app.models.enums import JobStatus, JobType
from app.schemas.common import Message
from app.schemas.ml import (
    ClusteringConfig,
    EmbeddingModelInfo,
    EmbeddingRequest,
    JobOut,
    Neighbour,
    ProjectionPoints,
    ProjectionRequest,
    ProjectionSetOut,
    SemanticSearchRequest,
)
from app.services import audit, jobs
from app.services.annotations.service import consensus_for_answers
from app.services.clustering.algorithms import resolve_parameters as resolve_cluster_params
from app.services.embeddings.encoders import (
    available_models,
    default_model,
    get_encoder,
    is_model_allowed,
    is_multilingual,
    multilingual_models,
)
from app.services.embeddings.service import embedding_coverage, nearest_neighbours
from app.services.projections.service import create_projection_set

router = APIRouter(tags=["machine learning"])


def dataset_label(record: DatasetImport | None) -> str:
    """Human name of an import: dataset_name from the file, the submitted system, or the file name."""
    if record is None:
        return "Deleted import"
    name = (record.stats or {}).get("dataset_name") or record.options.get("system_name") or record.filename
    return f"{name} · {record.created_at:%Y-%m-%d}"


def _project_question_ids(db, project_id: uuid.UUID, ids: list[uuid.UUID] | None) -> list[uuid.UUID]:
    all_ids = list(db.scalars(select(Question.id).where(Question.project_id == project_id)))
    if not ids:
        return all_ids
    unknown = set(ids) - set(all_ids)
    if unknown:
        raise NotFoundError("Question not found in this project", details={"question_ids": [str(u) for u in unknown]})
    return list(dict.fromkeys(ids))


def _check_model(model: str | None) -> str:
    model = model or default_model()
    if not is_model_allowed(model):
        raise ValidationFailed(f"Embedding model '{model}' is not allowed", details={"allowed": available_models()})
    return model


# ---------------------------------------------------------------------------------------------- embeddings


@router.get("/embedding-models", response_model=list[EmbeddingModelInfo])
def list_embedding_models(_: CurrentUser) -> list[EmbeddingModelInfo]:
    multi = multilingual_models()
    return [EmbeddingModelInfo(name=m, multilingual=m in multi, is_default=m == default_model()) for m in available_models()]


@router.get("/projects/{project_id}/embeddings")
def embedding_status(access: Viewer, db: DB) -> list[dict]:
    return embedding_coverage(db, access.project.id)


@router.post("/projects/{project_id}/embeddings", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def generate(body: EmbeddingRequest, access: Annotator, db: DB) -> ProcessingJob:
    model = _check_model(body.model)
    qids = _project_question_ids(db, access.project.id, body.question_ids)
    job = jobs.enqueue(
        db,
        access.project.id,
        JobType.EMBEDDING,
        {"model": model, "question_ids": [str(q) for q in qids], "force": body.force, "then_project": body.then_project},
        access.user.id,
    )
    audit.record(db, "embeddings.generate", "job", job.id, user_id=access.user.id, project_id=access.project.id, model=model)
    db.commit()
    jobs.dispatch_inline_if_configured([job.id])
    db.refresh(job)
    return job


@router.get("/projects/{project_id}/answers/{answer_id}/similar", response_model=list[Neighbour])
def similar_answers(
    answer_id: uuid.UUID, access: Viewer, db: DB, model: str | None = None, k: int = 10, scope: str = "question"
) -> list[Neighbour]:
    """Nearest neighbours by cosine similarity on the stored high-dimensional embedding (pgvector)."""
    model = _check_model(model)
    row = db.execute(
        select(Answer, Question.project_id).join(Question).where(Answer.id == answer_id)
    ).first()
    if row is None or row[1] != access.project.id:
        raise NotFoundError("Answer not found")
    answer = row[0]
    vector = db.scalar(select(Embedding.vector).where(Embedding.answer_id == answer_id, Embedding.model_name == model))
    if vector is None:
        raise NotFoundError(f"No embedding for this answer with model {model}", code="embedding_missing")
    if scope == "project":
        if not is_multilingual(model):
            qids = list(db.scalars(select(Question.id).where(Question.project_id == access.project.id, Question.language == db.get(Question, answer.question_id).language)))
        else:
            qids = _project_question_ids(db, access.project.id, None)
    else:
        qids = [answer.question_id]
    return _neighbours(db, np.asarray(vector), model, qids, max(1, min(k, 100)), exclude=answer_id)


def _neighbours(db, vector, model, qids, k, exclude=None) -> list[Neighbour]:
    hits = nearest_neighbours(db, vector, model, qids, k, exclude_answer_id=exclude)
    if not hits:
        return []
    answers = {a.id: a for a in db.scalars(select(Answer).where(Answer.id.in_([h[0] for h in hits])))}
    cons = consensus_for_answers(db, list(answers))
    return [
        Neighbour(
            answer_id=aid,
            similarity=round(sim, 4),
            text=answers[aid].text,
            question_id=answers[aid].question_id,
            language=answers[aid].language,
            consensus_label=cons[aid].label.value if cons[aid].label else None,
        )
        for aid, sim in hits
        if aid in answers
    ]


@router.post("/projects/{project_id}/search/semantic", response_model=list[Neighbour])
def semantic_search(body: SemanticSearchRequest, access: Viewer, db: DB) -> list[Neighbour]:
    """Embed a free-text query with the chosen model and return the most similar answers."""
    model = _check_model(body.model)
    qids = _project_question_ids(db, access.project.id, body.question_ids)
    vector = get_encoder(model).encode([embedding_text(body.query)])[0]
    return _neighbours(db, vector, model, qids, body.k)


# --------------------------------------------------------------------------------------------- projections


@router.post("/projects/{project_id}/projections", response_model=ProjectionSetOut, status_code=status.HTTP_202_ACCEPTED)
def create_projection(body: ProjectionRequest, access: Annotator, db: DB) -> ProjectionSet:
    model = _check_model(body.embedding_model)
    qids = _project_question_ids(db, access.project.id, body.question_ids)
    if len(qids) > 1:
        languages = set(db.scalars(select(Answer.language).where(Answer.question_id.in_(qids)).distinct()))
        if len(languages) > 1 and not is_multilingual(model):
            raise ValidationFailed(
                f"These questions contain answers in {len(languages)} languages, but {model} is an English-only model. "
                "Use a multilingual model so vectors from different languages are comparable.",
                code="model_not_multilingual",
            )
    clustering = None
    if body.clustering is not None:
        try:
            resolve_cluster_params(body.clustering.algorithm, body.clustering.parameters)
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from exc
        clustering = body.clustering.model_dump()
    try:
        ps = create_projection_set(db, access.project.id, qids, body.algorithm, body.parameters, body.random_seed, model, access.user.id, body.name, clustering)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    job = jobs.enqueue(db, access.project.id, JobType.PROJECTION, {"projection_set_id": str(ps.id)}, access.user.id)
    audit.record(db, "projection.create", "projection_set", ps.id, user_id=access.user.id, project_id=access.project.id, algorithm=body.algorithm, job_id=job.id)
    db.commit()
    jobs.dispatch_inline_if_configured([job.id])
    db.refresh(ps)
    return ps


@router.get("/projects/{project_id}/projections", response_model=list[ProjectionSetOut])
def list_projections(access: Viewer, db: DB, question_id: uuid.UUID | None = None) -> list[ProjectionSet]:
    query = select(ProjectionSet).where(ProjectionSet.project_id == access.project.id)
    if question_id:
        query = query.where(ProjectionSet.question_ids.contains([str(question_id)]))
    return list(db.scalars(query.order_by(ProjectionSet.created_at.desc())))


def _get_projection(db, project_id: uuid.UUID, projection_id: uuid.UUID) -> ProjectionSet:
    ps = db.get(ProjectionSet, projection_id)
    if ps is None or ps.project_id != project_id:
        raise NotFoundError("Projection not found")
    return ps


@router.get("/projects/{project_id}/projections/{projection_id}", response_model=ProjectionSetOut)
def get_projection(projection_id: uuid.UUID, access: Viewer, db: DB) -> ProjectionSet:
    return _get_projection(db, access.project.id, projection_id)


@router.get("/projects/{project_id}/projections/{projection_id}/points", response_model=ProjectionPoints)
def projection_points(projection_id: uuid.UUID, access: Viewer, db: DB) -> ProjectionPoints:
    ps = _get_projection(db, access.project.id, projection_id)
    if ps.status != JobStatus.COMPLETED:
        raise ConflictError(f"Projection is {ps.status.value}", code="projection_not_ready")
    rows = db.execute(
        select(
            ProjectionPoint.answer_id,
            ProjectionPoint.x,
            ProjectionPoint.y,
            ProjectionPoint.cluster_id,
            Answer.question_id,
            Answer.language,
            Answer.source_type,
            Answer.source_model,
            Answer.text,
            Answer.is_duplicate,
            ProjectionPoint.placed_later,
            Answer.import_id,
        )
        .join(Answer, Answer.id == ProjectionPoint.answer_id)
        .where(ProjectionPoint.projection_set_id == ps.id)
        .order_by(Answer.created_at, Answer.id)
    ).all()
    qids = [uuid.UUID(q) for q in ps.question_ids]
    q_index = {q: i for i, q in enumerate(qids)}
    # Which dataset (import) each answer came from; answers typed in by hand form their own group.
    import_ids = list(dict.fromkeys(r[11] for r in rows))
    imports = {i.id: i for i in db.scalars(select(DatasetImport).where(DatasetImport.id.in_([i for i in import_ids if i])))} if import_ids else {}
    datasets = [
        {"id": str(i) if i else None, "name": dataset_label(imports.get(i)) if i else "Entered manually"}
        for i in import_ids
    ]
    dataset_index = {i: n for n, i in enumerate(import_ids)}
    return ProjectionPoints(
        projection_set_id=ps.id,
        answer_ids=[r[0] for r in rows],
        x=[round(r[1], 5) for r in rows],
        y=[round(r[2], 5) for r in rows],
        cluster=[r[3] for r in rows],
        question_index=[q_index.get(r[4], 0) for r in rows],
        question_ids=qids,
        language=[r[5] for r in rows],
        source_type=[r[6].value for r in rows],
        source_model=[r[7] for r in rows],
        text=[r[8] for r in rows],
        is_duplicate=[r[9] for r in rows],
        placed_later=[r[10] for r in rows],
        dataset_index=[dataset_index[r[11]] for r in rows],
        datasets=datasets,
    )


@router.delete("/projects/{project_id}/projections/{projection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_projection(projection_id: uuid.UUID, access: Owner, db: DB) -> None:
    ps = _get_projection(db, access.project.id, projection_id)
    audit.record(db, "projection.delete", "projection_set", ps.id, user_id=access.user.id, project_id=access.project.id)
    db.delete(ps)
    db.commit()


@router.post("/projects/{project_id}/projections/{projection_id}/clustering", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def recluster(projection_id: uuid.UUID, body: ClusteringConfig, access: Annotator, db: DB) -> ProcessingJob:
    ps = _get_projection(db, access.project.id, projection_id)
    if ps.status != JobStatus.COMPLETED:
        raise ConflictError("Projection is not ready yet")
    try:
        resolve_cluster_params(body.algorithm, body.parameters)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    job = jobs.enqueue(db, access.project.id, JobType.CLUSTERING, {"projection_set_id": str(ps.id), **body.model_dump()}, access.user.id)
    audit.record(db, "clustering.run", "projection_set", ps.id, user_id=access.user.id, project_id=access.project.id, algorithm=body.algorithm)
    db.commit()
    jobs.dispatch_inline_if_configured([job.id])
    db.refresh(job)
    return job


@router.get("/projects/{project_id}/projections/{projection_id}/clusters")
def clusters(projection_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    """Cluster summaries plus live annotation statistics per cluster."""
    ps = _get_projection(db, access.project.id, projection_id)
    point_rows = db.execute(
        select(ProjectionPoint.answer_id, ProjectionPoint.cluster_id).where(ProjectionPoint.projection_set_id == ps.id)
    ).all()
    cons = consensus_for_answers(db, [r[0] for r in point_rows])
    stats: dict[int, dict[str, int]] = {}
    for answer_id, cid in point_rows:
        key = -1 if cid is None else cid
        s = stats.setdefault(key, {"total": 0, "OK": 0, "BAD": 0, "UNSURE": 0, "conflict": 0, "unannotated": 0})
        s["total"] += 1
        c = cons[answer_id]
        if c.status == "conflict":
            s["conflict"] += 1
        elif c.label:
            s[c.label.value] += 1
        else:
            s["unannotated"] += 1
    summary = dict(ps.clustering or {})
    reps = {aid for c in summary.get("clusters", []) for aid in c.get("representative_answer_ids", [])}
    texts = {str(k): v for k, v in db.execute(select(Answer.id, Answer.text).where(Answer.id.in_([uuid.UUID(r) for r in reps]))).all()} if reps else {}
    for c in summary.get("clusters", []):
        c["annotation_stats"] = stats.get(c["cluster_id"], {})
        c["representatives"] = [{"answer_id": a, "text": texts.get(a, "")} for a in c.get("representative_answer_ids", [])]
    summary["outlier_stats"] = stats.get(-1, {})
    return summary


# -------------------------------------------------------------------------------------------------- jobs


@router.get("/projects/{project_id}/jobs", response_model=list[JobOut])
def list_jobs(access: Viewer, db: DB, active: bool = False, limit: int = 50) -> list[ProcessingJob]:
    query = select(ProcessingJob).where(ProcessingJob.project_id == access.project.id)
    if active:
        query = query.where(ProcessingJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING]))
    return list(db.scalars(query.order_by(ProcessingJob.created_at.desc()).limit(max(1, min(limit, 200)))))


@router.get("/projects/{project_id}/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, access: Viewer, db: DB) -> ProcessingJob:
    job = db.get(ProcessingJob, job_id)
    if job is None or job.project_id != access.project.id:
        raise NotFoundError("Job not found")
    return job


@router.post("/projects/{project_id}/jobs/{job_id}/cancel", response_model=Message)
def cancel_job(job_id: uuid.UUID, access: Annotator, db: DB) -> Message:
    job = get_job(job_id, access, db)
    if job.status != JobStatus.PENDING:
        raise ConflictError("Only pending jobs can be cancelled")
    job.status, job.message = JobStatus.CANCELLED, "Cancelled"
    db.commit()
    return Message(message="Job cancelled")


@router.post("/projects/{project_id}/jobs/{job_id}/retry", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def retry_job(job_id: uuid.UUID, access: Annotator, db: DB) -> ProcessingJob:
    job = get_job(job_id, access, db)
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise ConflictError("Only failed or cancelled jobs can be retried")
    if job.job_type == JobType.IMPORT:
        raise ConflictError("Imports cannot be retried; upload the file again")
    new = jobs.enqueue(db, job.project_id, job.job_type, dict(job.payload), access.user.id, "Retry")
    if job.job_type == JobType.PROJECTION:
        ps = db.get(ProjectionSet, uuid.UUID(job.payload["projection_set_id"]))
        if ps:
            ps.status = JobStatus.PENDING
    db.commit()
    jobs.dispatch_inline_if_configured([new.id])
    db.refresh(new)
    return new
