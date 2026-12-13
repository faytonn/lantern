import uuid
from collections import Counter

from fastapi import APIRouter, Query
from sqlalchemy import String, cast, func, select

from app.api.deps import DB, Annotator, Viewer, paginate
from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailed
from app.models import (
    Annotation,
    AnnotationEvent,
    Answer,
    EvaluationResult,
    EvaluationRun,
    ProcessingJob,
    Question,
    User,
)
from app.models.enums import AnnotationLabel, AnnotationOrigin, JobStatus, JobType
from app.schemas.common import Page
from app.schemas.ml import (
    AcceptPredictionsRequest,
    AnnotationEventOut,
    AnnotationOut,
    AnnotationRequest,
    AnnotationResult,
    AnnotationState,
    AnswerDetail,
)
from app.services import audit, jobs
from app.services.annotations.service import (
    annotations_by_answer,
    apply_annotations,
    consensus_from_labels,
    undo_last,
)
from app.services.embeddings.encoders import default_model
from app.services.evaluation.service import ALGORITHM, latest_run

router = APIRouter(tags=["annotations"])


def queue_evaluations(db, project, user_id: uuid.UUID, question_ids: set[uuid.UUID], trigger: str) -> list[uuid.UUID]:
    """Recalculate predictions after labels change. Re-uses the parameters and model of the latest run;
    skips questions that already have a pending evaluation job."""
    if not question_ids or not get_settings().auto_evaluate_after_annotation or not project.settings.get("auto_evaluate", True):
        return []
    pending = {
        p.payload.get("question_id")
        for p in db.scalars(
            select(ProcessingJob).where(
                ProcessingJob.project_id == project.id,
                ProcessingJob.job_type == JobType.EVALUATION,
                ProcessingJob.status == JobStatus.PENDING,
            )
        )
    }
    job_ids = []
    for qid in question_ids:
        if str(qid) in pending:
            continue
        previous = latest_run(db, qid)
        run = EvaluationRun(
            project_id=project.id,
            question_id=qid,
            algorithm=ALGORITHM,
            embedding_model=previous.embedding_model if previous else project.settings.get("embedding_model", default_model()),
            parameters=previous.parameters if previous else {},
            trigger=trigger,
            initiated_by=user_id,
        )
        db.add(run)
        db.flush()
        job_ids.append(
            jobs.enqueue(db, project.id, JobType.EVALUATION, {"evaluation_run_id": str(run.id), "question_id": str(qid)}, user_id, "Updating predictions").id
        )
    return job_ids


@router.post("/projects/{project_id}/annotations", response_model=AnnotationResult)
def annotate(body: AnnotationRequest, access: Annotator, db: DB) -> AnnotationResult:
    outcome = apply_annotations(db, access.project.id, access.user.id, body.answer_ids, body.label, body.comment)
    if outcome.batch_id:
        audit.record(
            db,
            "annotation.remove" if body.label is None else "annotation.set",
            "annotation_batch",
            outcome.batch_id,
            user_id=access.user.id,
            project_id=access.project.id,
            label=body.label.value if body.label else None,
            count=outcome.changed,
        )
    job_ids = queue_evaluations(db, access.project, access.user.id, outcome.question_ids, "annotation")
    db.commit()
    jobs.dispatch_inline_if_configured(job_ids)
    return AnnotationResult(batch_id=outcome.batch_id, changed=outcome.changed, unchanged=outcome.unchanged, evaluation_job_ids=job_ids)


@router.post("/projects/{project_id}/annotations/undo", response_model=AnnotationResult)
def undo(access: Annotator, db: DB) -> AnnotationResult:
    outcome = undo_last(db, access.project.id, access.user.id)
    audit.record(db, "annotation.undo", "annotation_batch", outcome.batch_id, user_id=access.user.id, project_id=access.project.id, count=outcome.changed)
    job_ids = queue_evaluations(db, access.project, access.user.id, outcome.question_ids, "undo")
    db.commit()
    jobs.dispatch_inline_if_configured(job_ids)
    return AnnotationResult(batch_id=outcome.batch_id, changed=outcome.changed, unchanged=0, evaluation_job_ids=job_ids)


@router.post("/projects/{project_id}/annotations/accept-predictions", response_model=AnnotationResult)
def accept_predictions(body: AcceptPredictionsRequest, access: Annotator, db: DB) -> AnnotationResult:
    """Explicitly turn confident predictions into your own annotations (origin=accepted_prediction).
    Answers without a committed prediction in that run are left unchanged."""
    run = db.get(EvaluationRun, body.evaluation_run_id)
    if run is None or run.project_id != access.project.id:
        raise NotFoundError("Evaluation run not found")
    results = db.execute(
        select(EvaluationResult.answer_id, EvaluationResult.predicted_label).where(
            EvaluationResult.evaluation_run_id == run.id,
            EvaluationResult.answer_id.in_(body.answer_ids),
            EvaluationResult.predicted_label.is_not(None),
            EvaluationResult.validation_status == "predicted",
        )
    ).all()
    by_label: dict[AnnotationLabel, list[uuid.UUID]] = {}
    for answer_id, label in results:
        by_label.setdefault(label, []).append(answer_id)
    if not by_label:
        raise ValidationFailed("None of the selected answers has a confident prediction to accept")
    changed = unchanged = 0
    questions: set[uuid.UUID] = set()
    batch = None
    for label, ids in by_label.items():
        outcome = apply_annotations(db, access.project.id, access.user.id, ids, label, "Accepted machine prediction", AnnotationOrigin.ACCEPTED_PREDICTION)
        changed += outcome.changed
        unchanged += outcome.unchanged
        questions |= outcome.question_ids
        batch = outcome.batch_id or batch
    audit.record(db, "annotation.accept_predictions", "evaluation_run", run.id, user_id=access.user.id, project_id=access.project.id, count=changed)
    job_ids = queue_evaluations(db, access.project, access.user.id, questions, "accept_predictions")
    db.commit()
    jobs.dispatch_inline_if_configured(job_ids)
    return AnnotationResult(batch_id=batch, changed=changed, unchanged=unchanged + len(body.answer_ids) - len(results), evaluation_job_ids=job_ids)


@router.get("/projects/{project_id}/annotations/state", response_model=AnnotationState)
def annotation_state(
    access: Viewer,
    db: DB,
    question_ids: list[uuid.UUID] = Query(...),
    view_user_id: uuid.UUID | None = Query(default=None, description="Also return this annotator's own labels (user_label)"),
) -> AnnotationState:
    valid = set(db.scalars(select(Question.id).where(Question.project_id == access.project.id, Question.id.in_(question_ids))))
    if len(valid) != len(set(question_ids)):
        raise NotFoundError("Question not found")
    answer_ids = list(db.scalars(select(Answer.id).where(Answer.question_id.in_(list(valid))).order_by(Answer.created_at, Answer.id)))
    grouped = annotations_by_answer(db, list(valid))
    out = AnnotationState(answer_ids=[], consensus_label=[], consensus_status=[], my_label=[], annotator_count=[], annotators=[], user_label=[] if view_user_id else None)
    for aid in answer_ids:
        rows = grouped.get(aid, [])
        c = consensus_from_labels((lab, o) for _, lab, o in rows)
        mine = next((lab.value for uid, lab, _ in rows if uid == access.user.id), None)
        out.answer_ids.append(aid)
        out.consensus_label.append(c.label.value if c.label else None)
        out.consensus_status.append(c.status)
        out.my_label.append(mine)
        out.annotator_count.append(len(rows))
        out.annotators.append([uid for uid, _, _ in rows])
        if view_user_id:
            out.user_label.append(next((lab.value for uid, lab, _ in rows if uid == view_user_id), None))
    return out


def _events_out(db, events: list[AnnotationEvent], with_text: bool = False) -> list[AnnotationEventOut]:
    names = dict(db.execute(select(User.id, User.username).where(User.id.in_({e.user_id for e in events}))).all()) if events else {}
    texts = dict(db.execute(select(Answer.id, Answer.text).where(Answer.id.in_({e.answer_id for e in events}))).all()) if with_text and events else {}
    out = []
    for e in events:
        item = AnnotationEventOut.model_validate(e)
        item.username = names.get(e.user_id)
        if with_text:
            item.answer_text = (texts.get(e.answer_id) or "")[:300]
        out.append(item)
    return out


@router.get("/projects/{project_id}/annotations/history", response_model=Page[AnnotationEventOut])
def history(
    access: Viewer,
    db: DB,
    answer_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    question_id: uuid.UUID | None = None,
    group: str = Query(default="event", pattern="^(event|batch)$"),
    page: int = 1,
    page_size: int = 50,
) -> Page[AnnotationEventOut]:
    offset, limit = paginate(page, page_size)
    query = select(AnnotationEvent).where(AnnotationEvent.project_id == access.project.id)
    if answer_id:
        query = query.where(AnnotationEvent.answer_id == answer_id)
    if user_id:
        query = query.where(AnnotationEvent.user_id == user_id)
    if question_id:
        query = query.where(AnnotationEvent.answer_id.in_(select(Answer.id).where(Answer.question_id == question_id)))
    if group == "batch":
        # One row per operation: the first event of each batch, with the batch size.
        sub = query.subquery()
        firsts = (
            select(sub.c.batch_id, func.min(sub.c.timestamp).label("ts"), func.count().label("n"), func.min(cast(sub.c.id, String)).label("first_id"))
            .group_by(sub.c.batch_id)
            .subquery()
        )
        total = db.scalar(select(func.count()).select_from(firsts)) or 0
        rows = db.execute(select(firsts.c.first_id, firsts.c.n).order_by(firsts.c.ts.desc()).offset(offset).limit(limit)).all()
        events = {str(e.id): e for e in db.scalars(select(AnnotationEvent).where(AnnotationEvent.id.in_([uuid.UUID(r[0]) for r in rows])))}
        ordered = [events[r[0]] for r in rows if r[0] in events]
        items = _events_out(db, ordered, with_text=True)
        for item, (_, n) in zip(items, rows, strict=False):
            item.batch_size = n
        return Page(items=items, total=total, page=page, page_size=limit)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    events = list(db.scalars(query.order_by(AnnotationEvent.timestamp.desc()).offset(offset).limit(limit)))
    return Page(items=_events_out(db, events, with_text=answer_id is None), total=total, page=page, page_size=limit)


@router.get("/projects/{project_id}/answers/{answer_id}/detail", response_model=AnswerDetail)
def answer_detail(answer_id: uuid.UUID, access: Viewer, db: DB) -> AnswerDetail:
    row = db.execute(select(Answer, Question).join(Question).where(Answer.id == answer_id)).first()
    if row is None or row[1].project_id != access.project.id:
        raise NotFoundError("Answer not found")
    answer, question = row
    annotations = list(db.scalars(select(Annotation).where(Annotation.answer_id == answer_id).order_by(Annotation.updated_at)))
    c = consensus_from_labels((a.label, a.origin) for a in annotations)
    run = latest_run(db, question.id)
    prediction = None
    if run:
        res = db.scalar(select(EvaluationResult).where(EvaluationResult.evaluation_run_id == run.id, EvaluationResult.answer_id == answer_id))
        if res:
            neighbour_ids = [uuid.UUID(n["answer_id"]) for n in res.nearest_neighbors]
            texts = {str(k): v for k, v in db.execute(select(Answer.id, Answer.text).where(Answer.id.in_(neighbour_ids))).all()} if neighbour_ids else {}
            prediction = {
                "evaluation_run_id": str(run.id),
                "run_created_at": run.created_at.isoformat(),
                "embedding_model": run.embedding_model,
                "predicted_label": res.predicted_label.value if res.predicted_label else None,
                "confidence": res.confidence,
                "support_ok": res.support_ok,
                "support_bad": res.support_bad,
                "is_conflicting": res.is_conflicting,
                "reason": res.reason,
                "validation_status": res.validation_status.value,
                "neighbours": [{**n, "text": texts.get(n["answer_id"], "")} for n in res.nearest_neighbors],
            }
    events = list(db.scalars(select(AnnotationEvent).where(AnnotationEvent.answer_id == answer_id).order_by(AnnotationEvent.timestamp.desc()).limit(50)))
    return AnswerDetail(
        answer={
            "id": str(answer.id),
            "text": answer.text,
            "language": answer.language,
            "source_type": answer.source_type.value,
            "source_model": answer.source_model,
            "external_id": answer.external_id,
            "is_duplicate": answer.is_duplicate,
            "metadata": answer.meta,
        },
        question={
            "id": str(question.id),
            "title": question.title,
            "text": question.text,
            "text_format": question.text_format,
            "language": question.language,
            "reference_answer": question.reference_answer,
        },
        annotations=[
            AnnotationOut(annotator_id=a.annotator_id, username=a.annotator.username, label=a.label, origin=a.origin.value, comment=a.comment, updated_at=a.updated_at)
            for a in annotations
        ],
        consensus={"status": c.status, "label": c.label.value if c.label else None, "counts": c.counts, "annotators": c.annotators},
        prediction=prediction,
        history=_events_out(db, events),
    )


def label_counts(labels: list[str | None]) -> dict[str, int]:
    return dict(Counter(lab or "none" for lab in labels))
