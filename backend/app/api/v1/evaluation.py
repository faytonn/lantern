import uuid

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select

from app.api.deps import DB, Annotator, Viewer, paginate
from app.core.errors import NotFoundError, ValidationFailed
from app.models import Answer, EvaluationResult, EvaluationRun, ProjectionSet, Question
from app.models.enums import JobType, ValidationStatus
from app.schemas.common import Page
from app.schemas.ml import EvaluationRequest, EvaluationRunOut, JobOut, Predictions
from app.services import audit, jobs
from app.services.embeddings.encoders import default_model, is_model_allowed
from app.services.evaluation import knn
from app.services.evaluation.review_queue import review_queue
from app.services.evaluation.service import ALGORITHM, latest_run

router = APIRouter(tags=["evaluation"])


def _question(db, project_id: uuid.UUID, question_id: uuid.UUID) -> Question:
    q = db.get(Question, question_id)
    if q is None or q.project_id != project_id:
        raise NotFoundError("Question not found")
    return q


@router.get("/evaluation/defaults")
def evaluation_defaults() -> dict:
    return {"algorithm": ALGORITHM, "parameters": knn.DEFAULT_PARAMS}


@router.post("/projects/{project_id}/evaluations", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def start_evaluation(body: EvaluationRequest, access: Annotator, db: DB):
    q = _question(db, access.project.id, body.question_id)
    model = body.embedding_model or (latest_run(db, q.id).embedding_model if latest_run(db, q.id) else default_model())
    if not is_model_allowed(model):
        raise ValidationFailed(f"Embedding model '{model}' is not allowed")
    try:
        params = knn.resolve_params(body.parameters)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    run = EvaluationRun(
        project_id=access.project.id,
        question_id=q.id,
        algorithm=ALGORITHM,
        embedding_model=model,
        parameters=params,
        trigger="manual",
        initiated_by=access.user.id,
    )
    db.add(run)
    db.flush()
    job = jobs.enqueue(db, access.project.id, JobType.EVALUATION, {"evaluation_run_id": str(run.id), "question_id": str(q.id)}, access.user.id)
    audit.record(db, "evaluation.run", "evaluation_run", run.id, user_id=access.user.id, project_id=access.project.id, parameters=params)
    db.commit()
    jobs.dispatch_inline_if_configured([job.id])
    db.refresh(job)
    return job


@router.get("/projects/{project_id}/evaluations", response_model=list[EvaluationRunOut])
def list_runs(access: Viewer, db: DB, question_id: uuid.UUID | None = None, limit: int = 50) -> list[EvaluationRun]:
    query = select(EvaluationRun).where(EvaluationRun.project_id == access.project.id)
    if question_id:
        query = query.where(EvaluationRun.question_id == question_id)
    return list(db.scalars(query.order_by(EvaluationRun.created_at.desc()).limit(max(1, min(limit, 500)))))


def _run(db, project_id: uuid.UUID, run_id: uuid.UUID) -> EvaluationRun:
    run = db.get(EvaluationRun, run_id)
    if run is None or run.project_id != project_id:
        raise NotFoundError("Evaluation run not found")
    return run


@router.get("/projects/{project_id}/evaluations/{run_id}", response_model=EvaluationRunOut)
def get_run(run_id: uuid.UUID, access: Viewer, db: DB) -> EvaluationRun:
    return _run(db, access.project.id, run_id)


@router.get("/projects/{project_id}/evaluations/{run_id}/results")
def run_results(
    run_id: uuid.UUID,
    access: Viewer,
    db: DB,
    validation_status: ValidationStatus | None = None,
    page: int = 1,
    page_size: int = 50,
) -> Page[dict]:
    run = _run(db, access.project.id, run_id)
    offset, limit = paginate(page, page_size)
    query = select(EvaluationResult, Answer.text).join(Answer, Answer.id == EvaluationResult.answer_id).where(EvaluationResult.evaluation_run_id == run.id)
    if validation_status:
        query = query.where(EvaluationResult.validation_status == validation_status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(EvaluationResult.confidence.desc()).offset(offset).limit(limit)).all()
    items = [
        {
            "answer_id": r.answer_id,
            "text": text,
            "predicted_label": r.predicted_label.value if r.predicted_label else None,
            "confidence": r.confidence,
            "support_ok": r.support_ok,
            "support_bad": r.support_bad,
            "is_conflicting": r.is_conflicting,
            "reason": r.reason,
            "validation_status": r.validation_status.value,
        }
        for r, text in rows
    ]
    return Page(items=items, total=total, page=page, page_size=limit)


@router.get("/projects/{project_id}/questions/{question_id}/predictions", response_model=Predictions)
def predictions(question_id: uuid.UUID, access: Viewer, db: DB, embedding_model: str | None = None) -> Predictions:
    _question(db, access.project.id, question_id)
    run = latest_run(db, question_id, embedding_model)
    if run is None:
        return Predictions(evaluation_run_id=None, created_at=None, answer_ids=[], predicted_label=[], confidence=[], validation_status=[], is_conflicting=[])
    rows = db.execute(
        select(
            EvaluationResult.answer_id,
            EvaluationResult.predicted_label,
            EvaluationResult.confidence,
            EvaluationResult.validation_status,
            EvaluationResult.is_conflicting,
        ).where(EvaluationResult.evaluation_run_id == run.id)
    ).all()
    return Predictions(
        evaluation_run_id=run.id,
        created_at=run.created_at,
        answer_ids=[r[0] for r in rows],
        predicted_label=[r[1].value if r[1] else None for r in rows],
        confidence=[r[2] for r in rows],
        validation_status=[r[3].value for r in rows],
        is_conflicting=[r[4] for r in rows],
    )


@router.get("/projects/{project_id}/review-queue")
def get_review_queue(
    access: Viewer,
    db: DB,
    question_id: uuid.UUID,
    projection_id: uuid.UUID | None = None,
    embedding_model: str | None = None,
    limit: int = Query(default=30, ge=1, le=200),
) -> dict:
    _question(db, access.project.id, question_id)
    if projection_id:
        ps = db.get(ProjectionSet, projection_id)
        if ps is None or ps.project_id != access.project.id:
            raise NotFoundError("Projection not found")
        model = embedding_model or ps.embedding_model
    else:
        run = latest_run(db, question_id)
        model = embedding_model or (run.embedding_model if run else default_model())
        ps = db.scalars(
            select(ProjectionSet)
            .where(ProjectionSet.question_id == question_id, ProjectionSet.embedding_model == model, ProjectionSet.status == "completed")
            .order_by(ProjectionSet.created_at.desc())
        ).first()
    return review_queue(db, question_id, model, ps.id if ps else None, limit)
